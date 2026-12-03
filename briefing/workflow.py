import os
from datetime import datetime, timedelta, timezone
from typing import Callable, Literal, TypedDict

import httpx
from langgraph.graph import END, START, StateGraph
from langsmith import Client
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from briefing.burden import county_burden
from briefing.conditions import PROFILES, ConditionProfile
from briefing.contracts import (
    ASTHMA_SCOPE, ConditionScope,
    Brief, Burden, CareClaim, Evidence, Operation, OperationOutcome, RegistryResult, ResearchActivity, RunStage, SearchArgs,
)
from briefing.evidence import EmbeddingFailed, GuidelineIndex, approval_evidence, ollama_url
from briefing.registry import search_clinical_trials, study_evidence
from briefing.source_http import EmptySourceResponse, call_source
from briefing.telemetry import span, trace_execution

TOOL = "search_clinical_trials"


class Checkpoint(BaseModel):
    scope: ConditionScope = ASTHMA_SCOPE
    guideline: list[Evidence]
    registry: RegistryResult
    arguments: SearchArgs
    selection: Literal["model", "default"]
    burden: Burden = Burden(status="not_requested")
    outcomes: dict[Operation, OperationOutcome] = Field(default_factory=dict)


class State(TypedDict, total=False):
    checkpoint: Checkpoint | None
    brief: Brief


class SearchDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: Literal["search_clinical_trials", "no_tool"]
    arguments: SearchArgs | None


def select_search(profile: ConditionProfile = PROFILES["asthma"]) -> tuple[SearchArgs, OperationOutcome]:
    default = SearchArgs(condition=profile.registry_query, population="adult-inclusive")
    schema = SearchDecision.model_json_schema()
    schema["$defs"]["SearchArgs"]["properties"]["condition"]["const"] = default.condition

    def decode(response: httpx.Response) -> SearchArgs | None:
        content = response.json()["message"].get("content")
        if content is None or (isinstance(content, str) and not content.strip()):
            raise EmptySourceResponse("No trial search decision")
        decision = SearchDecision.model_validate_json(content)
        if decision.tool == "no_tool" and decision.arguments is None:
            return None
        if decision.tool != TOOL or decision.arguments != default:
            raise ValueError("Trial search arguments differ from the confirmed condition scope")
        return decision.arguments

    try:
        # A structured decision keeps this routing step within a small generation budget.
        selected = call_source(
            "ollama.chat",
            lambda: httpx.post(f"{ollama_url()}/api/chat", timeout=35, json={
                "model": os.getenv("BRIEFING_TOOL_MODEL", "qwen3:4b"),
                "stream": False,
                "think": False,
                "options": {"temperature": 0, "num_predict": 96, "num_ctx": 2048},
                "format": schema,
                "messages": [
                    {"role": "system", "content":
                        "Choose whether to call search_clinical_trials. It searches ClinicalTrials.gov for "
                        "adult-inclusive treatment trials. If the request is in scope, return the tool with its "
                        "arguments. For an out-of-scope request, return no_tool with null arguments."},
                    {"role": "user", "content":
                        f"Find treatments being studied for {profile.scope.condition}. "
                        f"Use {profile.registry_query!r} as the registry condition."},
                ],
            }),
            decode,
        )
        return (selected, "available") if selected is not None else (default, "empty")
    except EmptySourceResponse:
        return default, "empty"
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        return default, "failed"


def build_workflow(index: GuidelineIndex | None, saved: Callable[[], RegistryResult | None],
                   persist: Callable[[str], bool], county_fips: str | None = None,
                   profile: ConditionProfile = PROFILES["asthma"], *,
                   record_stage: Callable[[RunStage], bool] | None = None):
    scope = profile.scope

    def begin(stage: RunStage):
        if record_stage is not None and not record_stage(stage):
            raise RuntimeError("Run lease expired before the next stage")

    def collect(state: State):
        if checkpoint := state.get("checkpoint"):
            if checkpoint.scope != scope:
                raise ValueError("Saved checkpoint scope does not match the queued briefing")
            return {}
        begin("guidelines")
        outcomes: dict[Operation, OperationOutcome] = {}
        guideline = []
        try:
            with span("retrieve_guidelines") as output:
                guideline = index.retrieve() if index else []
                output.update(status="ok", guideline_count=len(guideline))
        except EmptySourceResponse:
            outcomes.update(queryEmbedding="empty", guidelineSearch="skipped")
        except EmbeddingFailed:
            outcomes.update(queryEmbedding="failed", guidelineSearch="skipped")
        except (KeyError, ValueError, RuntimeError, TypeError):
            outcomes.update(queryEmbedding="available", guidelineSearch="failed")
        else:
            if index is None:
                outcomes.update(queryEmbedding="skipped", guidelineSearch="skipped")
            else:
                outcomes.update(queryEmbedding="available", guidelineSearch="available" if guideline else "empty")

        begin("prepare_trial_search")
        arguments, tool_outcome = select_search(profile)
        outcomes["toolSelection"] = tool_outcome
        begin("trial_search")
        try:
            registry = search_clinical_trials(arguments, profile)
        except httpx.HTTPError:
            registry = RegistryResult(
                trials=[], retrievedAt=datetime.now(timezone.utc), mode="unavailable",
                outcomes={"phase3Search": "failed", "phase2Search": "failed", "registryVersion": "skipped"},
            )
        if profile.include_unphased and registry.mode == "unavailable":
            registry.outcomes.setdefault("unphasedSearch", "skipped")
        outcomes.update(registry.outcomes)
        if registry.mode == "unavailable":
            previous = saved()
            if previous and datetime.now(timezone.utc) - previous.retrievedAt <= timedelta(days=7):
                registry = previous.model_copy(update={"mode": "saved", "outcomes": registry.outcomes})

        if county_fips:
            begin("community_burden")
        burden = county_burden(county_fips, profile.burden_measure)
        outcomes["countyEstimate"] = {
            "available": "available", "no_coverage": "empty", "unavailable": "failed", "not_requested": "skipped",
        }[burden.status]
        checkpoint = Checkpoint(
            scope=scope, guideline=guideline, registry=registry, arguments=arguments,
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
        approval, fda = approval_evidence(scope.conditionId) or (None, None)
        care = [
            CareClaim(text=next(field.value for field in source.fields if field.label == "Reviewed summary"),
                      citationId=source.id)
            for source in checkpoint.guideline
        ]
        sources = [*checkpoint.guideline, *(study_evidence(trial, registry) for trial in registry.trials)]
        if fda:
            sources.append(fda)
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
            condition=scope.condition, scope=scope,
            careNote=None if scope.evidencePackVersion else
            "This app has no curated guideline for this condition. Trial and organization evidence is shown when available.",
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
