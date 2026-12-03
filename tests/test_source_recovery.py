import json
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
    ("status", "content", "expected", "attempts"),
    [
        (503, "", "failed", 2),
        (200, "", "empty", 2),
        (200, '{"tool":"no_tool","arguments":null}', "empty", 1),
        (200, '{"tool":"unknown","arguments":null}', "failed", 2),
        (200, '{"tool":"search_clinical_trials","arguments":null}', "failed", 2),
        (200, '{"tool":"search_clinical_trials","arguments":{"condition":"COPD","population":"adult-inclusive"}}',
         "failed", 2),
        (200, json.dumps({"tool": "search_clinical_trials", "arguments": ARGUMENTS.model_dump()}), "available", 1),
    ],
)
def test_model_selection_validates_the_structured_decision(monkeypatch, status, content, expected, attempts):
    requests = []

    def post(url, *, json, **_):
        requests.append(json)
        return httpx.Response(status, request=httpx.Request("POST", url), json={"message": {"content": content}})

    monkeypatch.setattr(workflow.httpx, "post", post)
    monkeypatch.setattr("briefing.source_http.sleep", lambda _: None)
    assert workflow.select_search() == (ARGUMENTS, expected)
    assert len(requests) == attempts
    assert requests[0]["think"] is False
    assert requests[0]["format"]["properties"]["tool"]["enum"] == ["search_clinical_trials", "no_tool"]


def test_model_selection_uses_the_confirmed_registry_query(monkeypatch):
    profile = workflow.PROFILES["copd"]
    requested = SearchArgs(condition=profile.registry_query, population="adult-inclusive")

    def post(url, *, json: dict, **_):
        assert json["format"]["$defs"]["SearchArgs"]["properties"]["condition"]["const"] == requested.condition
        content = requested.model_dump_json()
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "message": {"content": '{"tool":"search_clinical_trials","arguments":' + content + '}'},
        })

    monkeypatch.setattr(workflow.httpx, "post", post)
    assert workflow.select_search(profile) == (requested, "available")
