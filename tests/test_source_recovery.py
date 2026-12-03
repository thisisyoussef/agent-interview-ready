from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest

from briefing import workflow
from briefing.contracts import SearchArgs, Trial
from briefing.evidence import GuidelineIndex


ARGUMENTS = SearchArgs(condition="Asthma", population="adult-inclusive")
TRIAL = Trial(
    id="NCT01234567", name="Synthetic intervention", population="Adults", phases=["3"],
    status="Recruiting", date=None, sponsor="Example sponsor", collaborators=[],
    results="No results posted", locations="Unknown",
)


@pytest.mark.parametrize(
    ("phase3", "phase2", "version", "pipeline", "use_saved"),
    [
        ("match", "failed", "empty", "partial", False),
        ("failed", "match", "failed", "partial", False),
        ("empty", "failed", "available", "outage", False),
        ("empty", "empty", "failed", "no_matches", False),
        ("failed", "failed", "failed", "fallback", True),
    ],
)
def test_registry_calls_keep_independent_results(monkeypatch, phase3, phase2, version, pipeline, use_saved):
    def respond(request):
        if request.url.path.endswith("/version"):
            if version == "failed":
                return httpx.Response(503)
            return httpx.Response(200, json={"dataTimestamp": "2026-12-03"} if version == "available" else {})
        outcome = phase3 if "PHASE3" in request.url.params["filter.advanced"] else phase2
        if outcome == "failed":
            return httpx.Response(503)
        return httpx.Response(200, json={"studies": [{}] if outcome == "match" else []})

    client = httpx.Client(transport=httpx.MockTransport(respond))
    monkeypatch.setattr("briefing.registry.httpx.Client", lambda **_: client)
    monkeypatch.setattr("briefing.registry.normalize", lambda _record, _profile: TRIAL)
    monkeypatch.setattr(workflow, "select_search", lambda _profile: (ARGUMENTS, "available"))

    def saved():
        assert pipeline in {"outage", "fallback"}
        return workflow.RegistryResult(
            trials=[TRIAL], retrievedAt=datetime.now(timezone.utc), mode="live",
        ) if use_saved else None

    brief = workflow.build_workflow(SimpleNamespace(retrieve=lambda: []), saved, lambda _: True).invoke({})["brief"]
    assert brief.registry == pipeline
    assert brief.activity.outcomes["phase3Search"] == ("available" if phase3 == "match" else phase3)
    assert brief.activity.outcomes["phase2Search"] == ("available" if phase2 == "match" else phase2)
    assert brief.activity.outcomes["registryVersion"] == version
    assert (TRIAL.id in brief.evidence) == (pipeline in {"partial", "fallback"})
    assert bool(brief.sections.organizationsInvolved.organizations) == (pipeline in {"partial", "fallback"})
    assert brief.approval.citationId in brief.evidence


@pytest.mark.parametrize(
    ("embed_payload", "query_fails", "embedding", "search", "care"),
    [
        ([], False, "empty", "skipped", "unavailable"),
        (None, False, "failed", "skipped", "unavailable"),
        ([[0.5]], True, "available", "failed", "unavailable"),
        ([[0.5]], False, "available", "empty", "insufficient_evidence"),
    ],
)
def test_guideline_coverage_is_distinct_from_call_failure(monkeypatch, embed_payload, query_fails, embedding, search, care):
    def embed(url, **_):
        request = httpx.Request("POST", url)
        if embed_payload is None:
            raise httpx.ReadTimeout("Synthetic timeout", request=request)
        return httpx.Response(200, request=request, json={"embeddings": embed_payload})

    def query(*_, **__):
        assert embedding == "available"
        if query_fails:
            raise ValueError("Synthetic index failure")
        return SimpleNamespace(points=[])

    monkeypatch.setattr("briefing.evidence.httpx.post", embed)
    monkeypatch.setattr(workflow, "select_search", lambda _profile: (ARGUMENTS, "empty"))
    monkeypatch.setattr(workflow, "search_clinical_trials", lambda _arguments, _profile: workflow.RegistryResult(
        trials=[TRIAL], retrievedAt=datetime.now(timezone.utc), mode="live",
    ))
    graph = workflow.build_workflow(GuidelineIndex(SimpleNamespace(query_points=query)), lambda: None, lambda _: True)
    brief = graph.invoke({})["brief"]
    assert brief.sections.standardOfCare.status == care
    assert brief.activity.outcomes["queryEmbedding"] == embedding
    assert brief.activity.outcomes["guidelineSearch"] == search
    assert TRIAL.id in brief.evidence


@pytest.mark.parametrize(
    ("status", "payload", "expected"),
    [
        (503, {}, "failed"),
        (200, {"message": {"content": ""}}, "empty"),
        (200, {"message": {"tool_calls": [{"function": {"name": "unknown"}}]}}, "failed"),
        (200, {"message": {"tool_calls": [{"function": {
            "name": "search_clinical_trials", "arguments": ARGUMENTS.model_dump(),
        }}]}}, "available"),
    ],
)
def test_model_selection_uses_validated_defaults_when_it_cannot_select(monkeypatch, status, payload, expected):
    monkeypatch.setattr(workflow.httpx, "post", lambda url, **_: httpx.Response(
        status, request=httpx.Request("POST", url), json=payload,
    ))
    assert workflow.select_search() == (ARGUMENTS, expected)
