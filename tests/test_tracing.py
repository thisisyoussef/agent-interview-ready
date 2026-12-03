import json
from unittest.mock import Mock

import httpx
import pytest
from langsmith import Client

from briefing import burden, registry, source_http, workflow
from briefing.evidence import guideline_pack


@pytest.fixture
def trace_client(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setattr(source_http, "sleep", lambda _: None)
    client = Mock(spec=Client)
    return client


def test_workflow_trace_records_attempts_without_payloads(trace_client, monkeypatch):
    secret = "private-provider-text-and-user-input"
    county = "12345"
    request = httpx.Request("GET", f"https://example.test/{secret}?fips={county}")
    responses = iter([
        httpx.Response(503, request=request, text=secret),
        httpx.Response(200, request=request, json=[{
            "locationname": secret, "stateabbr": "MI", "year": "2023",
            "data_value": "12", "low_confidence_limit": "10",
            "high_confidence_limit": "14", "data_value_unit": "%",
        }]),
    ])
    index = Mock()
    index.retrieve.return_value = guideline_pack()
    monkeypatch.setattr(burden.httpx, "get", lambda *args, **kwargs: next(responses))
    monkeypatch.setattr(workflow, "select_search", lambda _profile: (
        workflow.SearchArgs(condition="Asthma", population="adult-inclusive"), "empty",
    ))
    monkeypatch.setattr(workflow, "search_clinical_trials", lambda _arguments, _profile: workflow.RegistryResult(
        trials=[], retrievedAt="2026-12-03T00:00:00Z", mode="live",
    ))

    graph = workflow.build_workflow(index, lambda: None, lambda _: True, county)
    brief = workflow.invoke_workflow(graph, None, trace_client)
    assert brief.burden.location == f"{secret}, MI"
    starts = [call.kwargs for call in trace_client.create_run.call_args_list]
    finishes = {call.kwargs["run_id"]: call.kwargs for call in trace_client.update_run.call_args_list}
    assert [start["name"] for start in starts] == [
        "briefing.workflow", "collect_evidence", "retrieve_guidelines",
        "cdc.places", "cdc.places", "validate_brief",
    ]
    assert all(start["inputs"] == {} for start in starts)
    root, collect, _, first, second, validation = starts
    assert first["parent_run_id"] == second["parent_run_id"] == collect["id"]
    assert collect["parent_run_id"] == validation["parent_run_id"] == root["id"]
    assert finishes[first["id"]]["error"] == "http_503"
    assert finishes[first["id"]]["outputs"]["will_retry"] is True
    assert finishes[second["id"]]["outputs"] == {
        "attempt": 2, "max_attempts": 2, "http_status": 200, "status": "ok", "will_retry": False,
    }
    assert finishes[root["id"]]["outputs"]["burden_status"] == "available"
    captured = json.dumps([starts, list(finishes.values())], default=str)
    assert secret not in captured
    assert county not in captured


@pytest.mark.parametrize(("status", "expected_calls"), [(429, 2), (503, 2), (403, 1)])
def test_cdc_exhaustion_preserves_unavailable(status, expected_calls, monkeypatch):
    monkeypatch.setattr(source_http, "sleep", lambda _: None)
    get = Mock(return_value=httpx.Response(status, request=httpx.Request("GET", "https://example.test")))
    monkeypatch.setattr(burden.httpx, "get", get)
    assert burden.county_burden("12345").status == "unavailable"
    assert get.call_count == expected_calls


def test_trace_sink_failure_keeps_graph_available(trace_client):
    trace_client.create_run.side_effect = OSError("trace sink unavailable")
    checkpoint = workflow.Checkpoint(
        guideline=guideline_pack(),
        registry=workflow.RegistryResult(trials=[], retrievedAt="2026-12-03T00:00:00Z", mode="live"),
        arguments=workflow.SearchArgs(condition="Asthma", population="adult-inclusive"),
        selection="default",
    )
    graph = workflow.build_workflow(Mock(), lambda: None, lambda _: True)
    assert workflow.invoke_workflow(graph, checkpoint, trace_client).registry == "no_matches"


def test_failed_registry_version_does_not_repeat_study_search(monkeypatch):
    monkeypatch.setattr(source_http, "sleep", lambda _: None)
    calls = []

    def handle(request):
        calls.append(request.url.path)
        if request.url.path.endswith("/version"):
            raise httpx.ReadTimeout("Synthetic provider timeout", request=request)
        return httpx.Response(200, json={"studies": []})

    client = httpx.Client(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(registry.httpx, "Client", lambda **kwargs: client)
    result = registry.search_clinical_trials(
        workflow.SearchArgs(condition="Asthma", population="adult-inclusive")
    )
    assert result.mode == "live"
    assert result.trials == []
    assert result.registryProcessedAt is None
    assert calls == ["/api/v2/studies", "/api/v2/studies", "/api/v2/version", "/api/v2/version"]


@pytest.mark.parametrize("phase2_recovers", [True, False])
def test_phase_retries_and_traces_remain_independent(trace_client, monkeypatch, phase2_recovers):
    attempts = {"PHASE3": 0, "PHASE2": 0, "version": 0}

    def handle(request):
        if request.url.path.endswith("/version"):
            attempts["version"] += 1
            return httpx.Response(200, json={"dataTimestamp": "2026-12-03"})
        phase = "PHASE3" if "PHASE3" in request.url.params["filter.advanced"] else "PHASE2"
        attempts[phase] += 1
        if phase == "PHASE2" and (attempts[phase] == 1 or not phase2_recovers):
            return httpx.Response(503, text="private-provider-response")
        return httpx.Response(200, json={"studies": [{"phase": phase}]})

    def normalize(record, _profile):
        phase = record["phase"].removeprefix("PHASE")
        return registry.Trial(
            id=f"NCT0000000{phase}", name=f"Intervention {phase}", phases=[phase], population="Adults",
            status="Recruiting", date=None, sponsor="Example sponsor", collaborators=[],
            results="No results posted", locations="Unknown",
        )

    client = httpx.Client(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(registry.httpx, "Client", lambda **kwargs: client)
    monkeypatch.setattr(registry, "normalize", normalize)
    monkeypatch.setattr(workflow, "select_search", lambda _profile: (
        workflow.SearchArgs(condition="Asthma", population="adult-inclusive"), "available",
    ))
    graph = workflow.build_workflow(Mock(retrieve=guideline_pack), lambda: None, lambda _: True)
    brief = workflow.invoke_workflow(graph, None, trace_client)

    assert attempts == {"PHASE3": 1, "PHASE2": 2, "version": 1}
    assert brief.registry == ("live" if phase2_recovers else "partial")
    assert [trial.id for trial in brief.trials] == (
        ["NCT00000003", "NCT00000002"] if phase2_recovers else ["NCT00000003"]
    )
    assert brief.activity.outcomes["phase3Search"] == "available"
    assert brief.activity.outcomes["phase2Search"] == ("available" if phase2_recovers else "failed")
    assert "NCT00000003" in brief.evidence
    assert brief.sections.organizationsInvolved.organizations[0].roles[0].studyId == "NCT00000003"

    starts = [call.kwargs for call in trace_client.create_run.call_args_list]
    finishes = {call.kwargs["run_id"]: call.kwargs for call in trace_client.update_run.call_args_list}
    phase2 = [finishes[start["id"]]["outputs"] for start in starts if start["name"] == "clinicaltrials.studies.phase2"]
    assert [(entry["attempt"], entry["will_retry"]) for entry in phase2] == [(1, True), (2, False)]
    assert phase2[0]["error_code"] == "http_503"
    assert phase2[1]["status"] == ("ok" if phase2_recovers else "failed")
    assert all(start["inputs"] == {} for start in starts)
    assert "private-provider-response" not in json.dumps(list(finishes.values()), default=str)
