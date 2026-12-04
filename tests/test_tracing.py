import json
from unittest.mock import Mock

import httpx
import pytest
from langsmith import Client

from briefing import burden, registry, source_http, workflow
from briefing.queue import RunQueue
from briefing.worker import execute_claim
from briefing.evidence import guideline_pack


@pytest.fixture
def trace_client(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setattr(source_http, "sleep", lambda _: None)
    client = Mock(spec=Client)
    return client


def test_workflow_trace_records_attempts_without_payloads(trace_client, monkeypatch, empty_public_sources):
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
    monkeypatch.setattr(burden.httpx, "get", lambda *args, **kwargs: next(responses))
    monkeypatch.setattr(workflow, "select_search", lambda _profile: (
        workflow.SearchArgs(condition="Asthma", population="adult-inclusive"), "empty",
    ))
    monkeypatch.setattr(workflow, "search_clinical_trials", lambda _arguments, _profile: workflow.RegistryResult(
        trials=[], retrievedAt="2026-12-03T00:00:00Z", mode="live",
    ))

    graph = workflow.build_workflow(lambda: None, lambda _: True, county, collect_public=empty_public_sources)
    brief = workflow.invoke_workflow(graph, None, trace_client)
    assert brief.burden.location == f"{secret}, MI"
    starts = [call.kwargs for call in trace_client.create_run.call_args_list]
    finishes = {call.kwargs["run_id"]: call.kwargs for call in trace_client.update_run.call_args_list}
    assert [start["name"] for start in starts] == [
        "briefing.workflow", "collect_evidence", "collect_public_sources", "select_trial_tool", "search_trials",
        "retrieve_county_burden", "cdc.places", "cdc.places", "save_checkpoint", "validate_brief",
    ]
    root, collect, _, selection, _, county_stage, first, second, _, validation = starts
    assert first["parent_run_id"] == second["parent_run_id"] == county_stage["id"]
    assert county_stage["parent_run_id"] == collect["id"]
    assert collect["parent_run_id"] == validation["parent_run_id"] == root["id"]
    assert collect["inputs"] == {"checkpoint_present": False, "county_requested": True}
    assert finishes[selection["id"]]["outputs"]["model_outcome"] == "empty"
    assert finishes[selection["id"]]["outputs"]["selection"] == "default"
    assert first["inputs"] == {
        "dataset": "swc5-untb", "measure": "CASTHMA", "estimate_type": "CrdPrv",
        "attempt": 1, "max_attempts": 2, "timeout_seconds": 8,
    }
    assert second["inputs"]["attempt"] == 2
    assert finishes[first["id"]]["error"] == "http_503"
    assert finishes[first["id"]]["outputs"]["will_retry"] is True
    assert finishes[first["id"]]["outputs"]["retry_delay_ms"] == 250
    assert finishes[second["id"]]["outputs"] == {
        "http_status": 200, "status": "ok", "will_retry": False, "estimate_status": "available",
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
    graph = workflow.build_workflow(lambda: None, lambda _: True)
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
def test_phase_retries_and_traces_remain_independent(trace_client, monkeypatch, phase2_recovers, empty_public_sources):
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
    graph = workflow.build_workflow(lambda: None, lambda _: True, collect_public=empty_public_sources)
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
    phase2 = [
        (start["inputs"], finishes[start["id"]]["outputs"])
        for start in starts if start["name"] == "clinicaltrials.studies.phase2"
    ]
    assert [(inputs["attempt"], output["will_retry"]) for inputs, output in phase2] == [(1, True), (2, False)]
    assert phase2[0][1]["error_code"] == "http_503"
    assert phase2[1][1]["status"] == ("ok" if phase2_recovers else "failed")
    if phase2_recovers:
        assert phase2[1][1]["selected_count"] == 1
    captured = json.dumps([starts, list(finishes.values())], default=str)
    assert "private-provider-response" not in captured
    assert "NCT00000003" not in captured
    assert "Example sponsor" not in captured


@pytest.mark.parametrize(
    ("case", "expected_root", "failed_span", "expected_error"),
    [
        ("success", "completed", None, None),
        ("invalid_checkpoint", "failed", "load_checkpoint", "invalid_checkpoint"),
        ("lost_publication_lease", "lease_lost", "publish_run", "lease_expired"),
        ("invalid_brief", "failed", "validate_brief", "invalid_brief"),
    ],
)
def test_worker_traces_checkpoint_validation_and_publication(
    tmp_path, trace_client, monkeypatch, case, expected_root, failed_span, expected_error, empty_public_sources,
):
    queue = RunQueue(tmp_path / "runs.sqlite")
    queued = queue.enqueue()
    claim = queue.claim()
    checkpoint = workflow.Checkpoint(
        collectedPack=empty_public_sources(None)[0],
        guideline=guideline_pack(),
        registry=workflow.RegistryResult(trials=[], retrievedAt="2026-12-03T00:00:00Z", mode="live"),
        arguments=workflow.SearchArgs(condition="Asthma", population="adult-inclusive"),
        selection="default",
    )
    if case == "invalid_checkpoint":
        payload = "private broken checkpoint"
    else:
        payload = checkpoint.model_dump_json()
    assert queue.save_checkpoint(claim, payload)
    with queue.connection() as db:
        db.execute("UPDATE runs SET lease = 0")
    claim = queue.claim()
    if case == "lost_publication_lease":
        monkeypatch.setattr(queue, "finish", lambda *_: False)
    if case == "invalid_brief":
        approval, fda = workflow.approval_evidence()
        approval.citationId = "private invalid citation"
        monkeypatch.setattr(workflow, "approval_evidence", lambda *_: (approval, fda))

    execute_claim(queue, claim, trace_client)
    starts = {call.kwargs["name"]: call.kwargs for call in trace_client.create_run.call_args_list}
    finishes = {call.kwargs["run_id"]: call.kwargs for call in trace_client.update_run.call_args_list}
    root = starts["briefing.worker_run"]
    assert root["inputs"]["checkpoint_present"] is True
    assert root["inputs"]["lease_attempt"] == 2
    assert finishes[root["id"]]["outputs"]["publication_status"] == expected_root
    if case != "invalid_checkpoint":
        assert starts["briefing.workflow"]["parent_run_id"] == root["id"]
        assert finishes[starts["collect_evidence"]["id"]]["outputs"]["reused_checkpoint"] is True
        assert "collect_public_sources" not in starts
    if failed_span:
        assert finishes[starts[failed_span]["id"]]["error"] == expected_error
    assert queue.read(queued.id).status == ("running" if case == "lost_publication_lease" else expected_root)
    captured = json.dumps([starts, list(finishes.values())], default=str)
    assert queued.id not in captured
    assert claim.token not in captured
    assert "private broken checkpoint" not in captured
    assert "private invalid citation" not in captured
