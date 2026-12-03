import os
from datetime import datetime, timedelta, timezone
from typing import Callable, Literal, TypedDict

import httpx
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ValidationError

from briefing.burden import county_burden
from briefing.conditions import PROFILES, ConditionProfile
from briefing.contracts import ASTHMA_SCOPE, Brief, Burden, CareClaim, ConditionScope, Evidence, RegistryResult, ResearchActivity, SearchArgs
from briefing.evidence import GuidelineIndex, approval_evidence, ollama_url
from briefing.registry import search_clinical_trials, study_evidence

TOOL = "search_clinical_trials"


class Checkpoint(BaseModel):
    scope: ConditionScope = ASTHMA_SCOPE
    guideline: list[Evidence]
    registry: RegistryResult
    arguments: SearchArgs
    selection: Literal["model", "default"]
    burden: Burden = Burden(status="not_requested")


class State(TypedDict, total=False):
    checkpoint: Checkpoint | None
    brief: Brief


def select_search(profile: ConditionProfile) -> tuple[SearchArgs, Literal["model", "default"]]:
    arguments = SearchArgs(condition=profile.registry_query, population="adult-inclusive")
    try:
        response = httpx.post(f"{ollama_url()}/api/chat", timeout=35, json={
            "model": os.getenv("BRIEFING_TOOL_MODEL", "qwen3:4b"),
            "stream": False,
            "think": True,
            "options": {"temperature": 0, "num_predict": 512, "num_ctx": 2048},
            "messages": [
                {"role": "user", "content":
                    f"Call the provided tool to find treatments and sponsors for {profile.scope.condition}. /no_think"},
            ],
            "tools": [{"type": "function", "function": {
                "name": TOOL,
                "description": f"Search trial records for {profile.scope.condition} in adult-inclusive trials",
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
        calls = response.json()["message"].get("tool_calls", [])
        if len(calls) == 1 and calls[0]["function"]["name"] == TOOL:
            requested = SearchArgs.model_validate(calls[0]["function"]["arguments"])
            if requested == arguments:
                return requested, "model"
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        pass
    return arguments, "default"


def build_workflow(index: GuidelineIndex | None, saved: Callable[[], RegistryResult | None],
                   persist: Callable[[str], bool], county_fips: str | None = None,
                   profile: ConditionProfile = PROFILES["asthma"]):
    scope = profile.scope
    def collect(state: State):
        checkpoint = state.get("checkpoint")
        if checkpoint:
            if checkpoint.scope != scope:
                raise ValueError("Saved checkpoint scope does not match the queued briefing")
            return {}
        try:
            guideline = index.retrieve() if index else []
        except (httpx.HTTPError, KeyError, ValueError, RuntimeError):
            guideline = []
        arguments, selection = select_search(profile)
        try:
            registry = search_clinical_trials(arguments, profile)
        except (httpx.HTTPError, KeyError, TypeError, ValueError, ValidationError):
            previous = saved()
            now = datetime.now(timezone.utc)
            registry = (
                previous.model_copy(update={"mode": "saved"})
                if previous and now - previous.retrievedAt <= timedelta(days=7)
                else RegistryResult(trials=[], retrievedAt=now, mode="unavailable")
            )
        checkpoint = Checkpoint(
            scope=scope, guideline=guideline, registry=registry, arguments=arguments, selection=selection,
            burden=county_burden(county_fips, profile.burden_measure),
        )
        if not persist(checkpoint.model_dump_json()):
            raise RuntimeError("Run lease expired before evidence could be saved")
        return {"checkpoint": checkpoint}

    def compose(state: State):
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
            case _:
                status = "live" if registry.trials else "no_matches"
        care_note = (
            "This brief covers selected guideline topics." if care
            else "Guideline evidence is unavailable for this run." if scope.evidencePackVersion
            else "This app has no curated guideline for this condition. Trial and organization evidence is shown when available."
        )
        return {"brief": Brief(
            condition=scope.condition, scope=scope, careNote=care_note,
            generatedAt=datetime.now(timezone.utc), snapshotDate=registry.retrievedAt,
            care=care[0] if care else None, additionalCare=care[1:], approval=approval, trials=registry.trials,
            burden=checkpoint.burden,
            evidence={source.id: source for source in sources}, registry=status,
            activity=ResearchActivity(
                tool=TOOL, selection=checkpoint.selection, arguments=checkpoint.arguments,
                candidates=registry.candidates, registryProcessedAt=registry.registryProcessedAt,
            ),
        )}

    graph = StateGraph(State)
    graph.add_node("collect_evidence", collect)
    graph.add_node("validate_brief", compose)
    graph.add_edge(START, "collect_evidence")
    graph.add_edge("collect_evidence", "validate_brief")
    graph.add_edge("validate_brief", END)
    return graph.compile()
