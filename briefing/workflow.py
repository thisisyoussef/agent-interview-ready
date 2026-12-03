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
    Brief, Burden, CareClaim, CollectedPack, Evidence, Operation, OperationOutcome, RegistryResult,
    ResearchActivity, RunStage, SearchArgs,
)
from briefing.evidence import EmbeddingFailed, GuidelineIndex, approval_evidence, ollama_thread_options, ollama_url
from briefing.registry import search_clinical_trials, study_evidence, study_searches
from briefing.source_http import EmptySourceResponse, call_source
from briefing.telemetry import LeaseExpired, span, trace_execution

TOOL = "search_clinical_trials"
SNAPSHOT_MAX_AGE = timedelta(days=7)


class Checkpoint(BaseModel):
    scope: ConditionScope = ASTHMA_SCOPE
    guideline: list[Evidence]
    collectedPack: CollectedPack | None = None
    publicEvidence: list[Evidence] = Field(default_factory=list)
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
    if profile.is_lookup:
        return default, "skipped"
    schema = SearchDecision.model_json_schema()
    schema["$defs"]["SearchArgs"]["properties"]["condition"]["const"] = default.condition

    model = os.getenv("BRIEFING_TOOL_MODEL", "qwen3:4b")
    timeout = 35

    def decode(response: httpx.Response) -> tuple[SearchArgs | None, dict[str, int]]:
        payload = response.json()
        content = payload["message"].get("content")
        if content is None or (isinstance(content, str) and not content.strip()):
            raise EmptySourceResponse("No trial search decision")
        decision = SearchDecision.model_validate_json(content)
        abstained = decision.tool == "no_tool" and decision.arguments is None
        if not abstained and (decision.tool != TOOL or decision.arguments != default):
            raise ValueError("Trial search arguments differ from the confirmed condition scope")
        usage = {}
        for source, field in (("prompt_eval_count", "input_tokens"), ("eval_count", "output_tokens")):
            value = payload.get(source)
            if type(value) is int and value >= 0:
                usage[field] = value
        return decision.arguments, usage

    try:
        # A structured decision keeps this routing step within a small generation budget.
        (selected, _usage) = call_source(
            "ollama.chat",
            lambda: httpx.post(f"{ollama_url()}/api/chat", timeout=timeout, json={
                "model": model,
                "stream": False,
                "think": False,
                "options": {"temperature": 0, "num_predict": 96, "num_ctx": 2048, **ollama_thread_options()},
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
            timeout_seconds=timeout,
            inputs={"model": model, "tool": TOOL},
            summarize=lambda result: {
                "decision": "selected" if result[0] is not None else "abstained",
                "arguments_valid": result[0] is not None,
                **result[1],
            },
        )
        return (selected, "available") if selected is not None else (default, "empty")
    except EmptySourceResponse:
        return default, "empty"
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        return default, "failed"


def build_workflow(index: GuidelineIndex | None, saved: Callable[[], RegistryResult | None],
                   persist: Callable[[str], bool], county_fips: str | None = None,
                   profile: ConditionProfile = PROFILES["asthma"], *,
                   collect_public: Callable[[ConditionProfile], tuple[CollectedPack, list[Evidence]]] | None = None,
                   record_stage: Callable[[RunStage], bool] | None = None):
    scope = profile.scope

    def begin(stage: RunStage):
        if record_stage is not None and not record_stage(stage):
            raise LeaseExpired("Run lease expired before the next stage")

    def collect(state: State):
        if checkpoint := state.get("checkpoint"):
            if checkpoint.scope != scope:
                raise ValueError("Saved checkpoint scope does not match the queued briefing")
            return {}
        outcomes: dict[Operation, OperationOutcome] = {}
        guideline = []
        with span("retrieve_guidelines", inputs={"store": "qdrant_local", "index_configured": index is not None}) as output:
            begin("guidelines")
            try:
                guideline = index.retrieve() if index is not None else []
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
            output.update(
                status="ok" if outcomes["guidelineSearch"] in {"available", "empty"} or index is None else "failed",
                embedding_outcome=outcomes["queryEmbedding"], search_outcome=outcomes["guidelineSearch"],
                guideline_count=len(guideline),
            )
            if output["status"] == "failed":
                output["error_code"] = (
                    "index_query_failed" if outcomes["queryEmbedding"] == "available" else "embedding_unavailable"
                )

        pack, public_evidence = collect_public(profile) if collect_public else (None, [])
        if pack:
            outcomes.update({provider: result.status for provider, result in pack.sources.items()})

        with span("select_trial_tool", inputs={"offered_tool": TOOL}) as output:
            begin("prepare_trial_search")
            arguments, tool_outcome = select_search(profile)
            selection = "model" if tool_outcome == "available" else "default"
            output.update(status="ok", model_outcome=tool_outcome, selection=selection)
            if not profile.is_lookup:
                output["validated_arguments"] = arguments.model_dump()
        outcomes["toolSelection"] = tool_outcome
        with span("search_trials", inputs={
            **({"condition": arguments.condition} if not profile.is_lookup else {}),
            "population": arguments.population,
            "snapshot_max_age_days": SNAPSHOT_MAX_AGE.days,
        }) as output:
            begin("trial_search")
            try:
                registry = search_clinical_trials(arguments, profile)
            except httpx.HTTPError:
                registry = RegistryResult(
                    trials=[], retrievedAt=datetime.now(timezone.utc), mode="unavailable",
                    outcomes={operation: "failed" for operation in study_searches(profile).values()},
                )
                registry.outcomes["registryVersion"] = "skipped"
            if profile.include_unphased and not profile.is_lookup and registry.mode == "unavailable":
                registry.outcomes.setdefault("unphasedSearch", "skipped")
            outcomes.update(registry.outcomes)
            snapshot = "not_needed"
            output["live_candidate_count"] = registry.candidates
            if registry.mode == "unavailable":
                previous = saved()
                snapshot = "missing"
                if previous:
                    age = datetime.now(timezone.utc) - previous.retrievedAt
                    output["snapshot_age_hours"] = round(age.total_seconds() / 3600, 1)
                    snapshot = "expired"
                    if age <= SNAPSHOT_MAX_AGE:
                        registry = previous.model_copy(update={"mode": "saved", "outcomes": registry.outcomes})
                        snapshot = "used"
            output.update(
                status="ok", registry_mode=registry.mode, operation_outcomes=registry.outcomes,
                snapshot_decision=snapshot, study_count=len(registry.trials),
            )

        with span("retrieve_county_burden", inputs={"requested": bool(county_fips), "measure_configured": profile.burden_measure is not None}) as output:
            if county_fips:
                begin("community_burden")
            burden = county_burden(county_fips, profile.burden_measure)
            outcomes["countyEstimate"] = {
                "available": "available", "no_coverage": "empty", "unavailable": "failed", "not_requested": "skipped",
            }[burden.status]
            output.update(status="ok", burden_status=burden.status)
        checkpoint = Checkpoint(
            scope=scope, guideline=guideline, registry=registry, arguments=arguments,
            collectedPack=pack, publicEvidence=public_evidence,
            selection=selection,
            burden=burden, outcomes=outcomes,
        )
        with span("save_checkpoint", inputs={"registry_mode": registry.mode}) as output:
            if not persist(checkpoint.model_dump_json()):
                raise LeaseExpired("Run lease expired before evidence could be saved")
            output.update(status="ok", persisted=True)
        return {"checkpoint": checkpoint}

    def compose(state: State):
        begin("validate_brief")
        checkpoint = state["checkpoint"]
        assert checkpoint is not None
        registry = checkpoint.registry
        approval_record = approval_evidence(scope.conditionId) if scope.evidencePackVersion else None
        approval, fda = approval_record or (None, None)
        care = [
            CareClaim(text=next(field.value for field in source.fields if field.label == "Reviewed summary"),
                      citationId=source.id)
            for source in checkpoint.guideline
        ]
        sources = [
            *checkpoint.guideline, *checkpoint.publicEvidence, *(study_evidence(trial, registry) for trial in registry.trials),
        ]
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
            generatedAt=datetime.now(timezone.utc), snapshotDate=registry.retrievedAt,
            care=care[0] if care else None, additionalCare=care[1:], approval=approval, trials=registry.trials,
            collectedPack=checkpoint.collectedPack,
            burden=checkpoint.burden,
            evidence={source.id: source for source in sources}, registry=status,
            activity=ResearchActivity(
                tool=TOOL, selection=checkpoint.selection, arguments=checkpoint.arguments,
                candidates=registry.candidates, registryProcessedAt=registry.registryProcessedAt,
                outcomes=checkpoint.outcomes,
            ),
        )}

    def collect_node(state: State):
        with span("collect_evidence", inputs={
            "checkpoint_present": state.get("checkpoint") is not None,
            "county_requested": bool(county_fips),
        }) as output:
            updates = collect(state)
            checkpoint = updates.get("checkpoint") or state["checkpoint"]
            output.update(
                status="ok", reused_checkpoint=not updates, tool_selection=checkpoint.selection,
                guideline_count=len(checkpoint.guideline), registry_mode=checkpoint.registry.mode,
                study_count=len(checkpoint.registry.trials), candidate_count=checkpoint.registry.candidates,
                burden_status=checkpoint.burden.status, operation_outcomes=checkpoint.outcomes,
            )
            return updates

    def validate_node(state: State):
        checkpoint = state["checkpoint"]
        assert checkpoint is not None
        with span("validate_brief", inputs={
            "guideline_count": len(checkpoint.guideline), "study_count": len(checkpoint.registry.trials),
            "registry_mode": checkpoint.registry.mode, "county_evidence_present": checkpoint.burden.evidence is not None,
        }) as output:
            try:
                updates = compose(state)
            except ValidationError as error:
                output.update(status="failed", error_code="invalid_brief", validation_error_count=error.error_count())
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
    with trace_execution("briefing.workflow", client, inputs={
        "checkpoint_present": checkpoint is not None,
    }) as output:
        brief = graph.invoke({"checkpoint": checkpoint})["brief"]
        output.update(
            status="ok", registry_status=brief.registry, study_count=len(brief.trials),
            care_claim_count=int(brief.care is not None) + len(brief.additionalCare),
            evidence_count=len(brief.evidence), burden_status=brief.burden.status,
            tool_selection=brief.activity.selection, operation_outcomes=brief.activity.outcomes,
        )
        return brief
