import os
from datetime import datetime, timedelta, timezone
from typing import Callable, Literal, TypedDict

import httpx
from langgraph.graph import END, START, StateGraph
from langsmith import Client
from pydantic import BaseModel, ValidationError

from briefing.burden import county_burden
from briefing.contracts import Brief, Burden, CareClaim, Evidence, RegistryResult, ResearchActivity, RunStage, SearchArgs
from briefing.evidence import GuidelineIndex, approval_evidence, ollama_url
from briefing.registry import search_clinical_trials, study_evidence
from briefing.source_http import call_source
from briefing.telemetry import span, trace_execution

TOOL = "search_clinical_trials"


class Checkpoint(BaseModel):
    guideline: list[Evidence]
    registry: RegistryResult
    arguments: SearchArgs
    selection: Literal["model", "default"]
    burden: Burden = Burden(status="not_requested")


class State(TypedDict, total=False):
    checkpoint: Checkpoint | None
    brief: Brief


def select_search() -> tuple[SearchArgs, Literal["model", "default"]]:
    arguments = SearchArgs(condition="Asthma", population="adult-inclusive")

    def decode(response: httpx.Response) -> SearchArgs:
        calls = response.json()["message"].get("tool_calls", [])
        if len(calls) != 1 or calls[0]["function"]["name"] != TOOL:
            raise ValueError("Expected one trial search tool call")
        return SearchArgs.model_validate(calls[0]["function"]["arguments"])

    try:
        return call_source(
            "ollama.chat",
            lambda: httpx.post(f"{ollama_url()}/api/chat", timeout=35, json={
                "model": os.getenv("BRIEFING_TOOL_MODEL", "qwen3:4b"),
                "stream": False,
                "think": True,
                "options": {"temperature": 0, "num_predict": 512, "num_ctx": 2048},
                "messages": [
                    {"role": "user", "content":
                        "Call the provided tool to find adult asthma treatments and sponsors. /no_think"},
                ],
                "tools": [{"type": "function", "function": {
                    "name": TOOL,
                    "description": "Search trial records for Asthma with population adult-inclusive",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "condition": {"type": "string", "enum": [arguments.condition]},
                            "population": {"type": "string", "enum": [arguments.population]},
                        },
                        "required": ["condition", "population"],
                    },
                }}],
            }),
            decode,
        ), "model"
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        return arguments, "default"


def build_workflow(index: GuidelineIndex, saved: Callable[[], RegistryResult | None],
                   persist: Callable[[str], bool], county_fips: str | None = None, *,
                   record_stage: Callable[[RunStage], bool] | None = None):
    def begin(stage: RunStage):
        if record_stage is not None and not record_stage(stage):
            raise RuntimeError("Run lease expired before the next stage")

    def collect(state: State):
        if state.get("checkpoint"):
            return {}
        begin("guidelines")
        try:
            with span("retrieve_guidelines") as output:
                guideline = index.retrieve()
                output.update(status="ok", guideline_count=len(guideline))
        except (httpx.HTTPError, KeyError, ValueError, RuntimeError):
            guideline = []
        begin("prepare_trial_search")
        arguments, selection = select_search()
        begin("trial_search")
        try:
            registry = search_clinical_trials(arguments)
        except (httpx.HTTPError, KeyError, TypeError, ValueError, ValidationError):
            previous = saved()
            now = datetime.now(timezone.utc)
            registry = (
                previous.model_copy(update={"mode": "saved"})
                if previous and now - previous.retrievedAt <= timedelta(days=7)
                else RegistryResult(trials=[], retrievedAt=now, mode="unavailable")
            )
        if county_fips:
            begin("community_burden")
        checkpoint = Checkpoint(
            guideline=guideline, registry=registry, arguments=arguments, selection=selection,
            burden=county_burden(county_fips),
        )
        if not persist(checkpoint.model_dump_json()):
            raise RuntimeError("Run lease expired before evidence could be saved")
        return {"checkpoint": checkpoint}

    def compose(state: State):
        begin("validate_brief")
        checkpoint = state["checkpoint"]
        assert checkpoint is not None
        registry = checkpoint.registry
        approval, fda = approval_evidence()
        care = [
            CareClaim(text=next(field.value for field in source.fields if field.label == "Reviewed summary"),
                      citationId=source.id)
            for source in checkpoint.guideline
        ]
        sources = [*checkpoint.guideline, fda, *(study_evidence(trial, registry) for trial in registry.trials)]
        if checkpoint.burden.evidence:
            sources.append(checkpoint.burden.evidence)
        match registry.mode:
            case "saved":
                status = "fallback"
            case "unavailable":
                status = "outage"
            case _:
                status = "live" if registry.trials else "no_matches"
        return {"brief": Brief(
            generatedAt=datetime.now(timezone.utc), snapshotDate=registry.retrievedAt,
            care=care[0] if care else None, additionalCare=care[1:], approval=approval, trials=registry.trials,
            burden=checkpoint.burden,
            evidence={source.id: source for source in sources}, registry=status,
            activity=ResearchActivity(
                tool=TOOL, selection=checkpoint.selection, arguments=checkpoint.arguments,
                candidates=registry.candidates, registryProcessedAt=registry.registryProcessedAt,
            ),
        )}

    def collect_node(state: State):
        with span("collect_evidence") as output:
            updates = collect(state)
            checkpoint = updates.get("checkpoint") or state["checkpoint"]
            output.update(
                status="ok", reused_checkpoint=not updates, tool_selection=checkpoint.selection,
                guideline_count=len(checkpoint.guideline), registry_mode=checkpoint.registry.mode,
                study_count=len(checkpoint.registry.trials), candidate_count=checkpoint.registry.candidates,
                burden_status=checkpoint.burden.status,
            )
            return updates

    def validate_node(state: State):
        with span("validate_brief") as output:
            try:
                updates = compose(state)
            except ValidationError:
                output.update(status="failed", error_code="invalid_brief")
                raise
            brief = updates["brief"]
            output.update(status="ok", citations_valid=True, evidence_count=len(brief.evidence))
            return updates

    graph = StateGraph(State)
    graph.add_node("collect_evidence", collect_node)
    graph.add_node("validate_brief", validate_node)
    graph.add_edge(START, "collect_evidence")
    graph.add_edge("collect_evidence", "validate_brief")
    graph.add_edge("validate_brief", END)
    return graph.compile()


def invoke_workflow(graph, checkpoint: Checkpoint | None, client: Client | None = None) -> Brief:
    with trace_execution("briefing.workflow", client) as output:
        brief = graph.invoke({"checkpoint": checkpoint})["brief"]
        output.update(
            status="ok", registry_status=brief.registry, study_count=len(brief.trials),
            care_claim_count=int(brief.care is not None) + len(brief.additionalCare),
            evidence_count=len(brief.evidence), burden_status=brief.burden.status,
        )
        return brief
