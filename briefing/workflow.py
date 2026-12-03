import os
from datetime import datetime, timedelta, timezone
from typing import Callable, Literal, TypedDict

import httpx
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from briefing.burden import county_burden
from briefing.contracts import (
    Brief, Burden, CareClaim, Evidence, Operation, OperationOutcome, RegistryResult, ResearchActivity, RunStage, SearchArgs,
)
from briefing.evidence import EmbeddingFailed, EmptyEmbeddings, GuidelineIndex, approval_evidence, ollama_url
from briefing.registry import search_clinical_trials, study_evidence

TOOL = "search_clinical_trials"


class Checkpoint(BaseModel):
    guideline: list[Evidence]
    registry: RegistryResult
    arguments: SearchArgs
    selection: Literal["model", "default"]
    burden: Burden = Burden(status="not_requested")
    outcomes: dict[Operation, OperationOutcome] = Field(default_factory=dict)


class State(TypedDict, total=False):
    checkpoint: Checkpoint | None
    brief: Brief


def select_search() -> tuple[SearchArgs, OperationOutcome]:
    arguments = SearchArgs(condition="Asthma", population="adult-inclusive")
    try:
        response = httpx.post(f"{ollama_url()}/api/chat", timeout=35, json={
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
        })
        response.raise_for_status()
        message = response.json()["message"]
        calls = message.get("tool_calls", [])
        if calls == [] or calls is None:
            return arguments, "empty"
        if not isinstance(calls, list) or len(calls) != 1 or calls[0]["function"]["name"] != TOOL:
            return arguments, "failed"
        return SearchArgs.model_validate(calls[0]["function"]["arguments"]), "available"
    except (httpx.HTTPError, httpx.InvalidURL, AttributeError, KeyError, TypeError, ValueError):
        return arguments, "failed"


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
        outcomes: dict[Operation, OperationOutcome] = {}
        guideline = []
        try:
            guideline = index.retrieve()
        except EmptyEmbeddings:
            outcomes.update(queryEmbedding="empty", guidelineSearch="skipped")
        except EmbeddingFailed:
            outcomes.update(queryEmbedding="failed", guidelineSearch="skipped")
        except (KeyError, ValueError, RuntimeError, TypeError):
            outcomes.update(queryEmbedding="available", guidelineSearch="failed")
        else:
            outcomes.update(queryEmbedding="available", guidelineSearch="available" if guideline else "empty")

        begin("prepare_trial_search")
        arguments, tool_outcome = select_search()
        outcomes["toolSelection"] = tool_outcome
        begin("trial_search")
        try:
            registry = search_clinical_trials(arguments)
        except httpx.HTTPError:
            registry = RegistryResult(
                trials=[], retrievedAt=datetime.now(timezone.utc), mode="unavailable",
                outcomes={"phase3Search": "failed", "phase2Search": "failed", "registryVersion": "skipped"},
            )
        outcomes.update(registry.outcomes)
        if registry.mode == "unavailable":
            previous = saved()
            if previous and datetime.now(timezone.utc) - previous.retrievedAt <= timedelta(days=7):
                registry = previous.model_copy(update={"mode": "saved", "outcomes": registry.outcomes})

        if county_fips:
            begin("community_burden")
        burden = county_burden(county_fips)
        outcomes["countyEstimate"] = {
            "available": "available", "no_coverage": "empty", "unavailable": "failed", "not_requested": "skipped",
        }[burden.status]
        checkpoint = Checkpoint(
            guideline=guideline, registry=registry, arguments=arguments,
            selection="model" if tool_outcome == "available" else "default",
            burden=burden, outcomes=outcomes,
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
            case "partial":
                status = "partial"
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
                outcomes=checkpoint.outcomes,
            ),
        )}

    graph = StateGraph(State)
    graph.add_node("collect_evidence", collect)
    graph.add_node("validate_brief", compose)
    graph.add_edge(START, "collect_evidence")
    graph.add_edge("collect_evidence", "validate_brief")
    graph.add_edge("validate_brief", END)
    return graph.compile()
