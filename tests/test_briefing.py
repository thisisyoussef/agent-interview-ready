import sqlite3
from datetime import datetime, timezone
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from briefing.api import app
from briefing.burden import county_burden
from briefing.contracts import Brief, Burden, RegistryResult, SearchArgs
from briefing.queue import RunQueue
from briefing.workflow import Checkpoint, build_workflow


def test_run_endpoints_validate_scope_and_queue(monkeypatch, tmp_path):
    monkeypatch.setenv("BRIEFING_STATE_DIR", str(tmp_path))
    with TestClient(app) as client:
        assert client.post("/runs", json={"condition": "What dose should I take?"}).status_code == 422
        assert client.post("/runs", json={"condition": "asthma", "countyFips": "12"}).status_code == 422
        run = client.post("/runs", json={"condition": "Adult Asthma", "countyFips": "26163"})
        assert run.status_code == 202
        assert client.get(run.headers["location"]).json() == run.json()
        assert client.get(f"/runs/{uuid4()}").status_code == 404
        claim = RunQueue(tmp_path / "runs.sqlite").claim()
        assert claim.id == run.json()["id"]
        assert claim.county_fips == "26163"
        queue = RunQueue(tmp_path / "runs.sqlite")
        assert queue.record_stage(claim, "guidelines")
        assert client.get(run.headers["location"]).json()["stage"] == "guidelines"


def test_replayed_submission_keeps_one_run_and_requires_same_scope(monkeypatch, tmp_path):
    monkeypatch.setenv("BRIEFING_STATE_DIR", str(tmp_path))
    request = {"condition": "Asthma", "countyFips": "26163", "requestId": str(uuid4())}
    queue = RunQueue(tmp_path / "runs.sqlite")
    with TestClient(app) as client:
        first = client.post("/runs", json=request)
        assert first.status_code == 202
        claim = queue.claim()
        assert claim.id == request["requestId"]
        assert queue.record_stage(claim, "trial_search")
        replay = client.post("/runs", json=request)
        assert replay.status_code == 202
        assert replay.headers["location"] == first.headers["location"]
        assert replay.json()["stage"] == "trial_search"
        assert queue.claim() is None
        assert client.post("/runs", json={**request, "countyFips": "42101"}).status_code == 409


def test_run_eta_counts_down_and_reestimates_by_stage(monkeypatch, tmp_path):
    monkeypatch.setenv("BRIEFING_STATE_DIR", str(tmp_path))
    now = 1000
    monkeypatch.setattr("briefing.queue.time.time", lambda: now)
    queue = RunQueue(tmp_path / "runs.sqlite")
    with TestClient(app) as client:
        request = {"condition": "Asthma"}
        county = client.post("/runs", json={**request, "countyFips": "26163"})
        now += 1
        brief = client.post("/runs", json=request)
        assert county.json()["estimatedSecondsRemaining"] > brief.json()["estimatedSecondsRemaining"]
        path = county.headers["location"]
        claim = queue.claim()
        assert claim.id == county.json()["id"]
        assert client.get(path).json()["estimatedSecondsRemaining"] is None

        assert queue.record_stage(claim, "prepare_trial_search")
        starting = client.get(path).json()["estimatedSecondsRemaining"]
        now += 6
        assert client.get(path).json()["estimatedSecondsRemaining"] == starting - 6
        now += 30
        assert client.get(path).json()["estimatedSecondsRemaining"] == 0

        assert queue.record_stage(claim, "trial_search")
        response = client.get(path).json()
        assert response["stage"] == "trial_search"
        assert 0 < response["estimatedSecondsRemaining"] < starting
        assert queue.finish(claim, None)
        assert client.get(path).json()["estimatedSecondsRemaining"] is None


def test_hosted_api_requires_token_and_preserves_retries_at_capacity(monkeypatch, tmp_path):
    monkeypatch.setenv("BRIEFING_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("BRIEFING_API_TOKEN", "test-secret")
    headers = {"Authorization": "Bearer test-secret"}
    request = {"condition": "asthma", "requestId": str(uuid4())}
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.post("/runs", json=request).status_code == 401
        first = client.post("/runs", json=request, headers=headers)
        assert first.status_code == 202
        assert client.get(first.headers["location"]).status_code == 401
        assert client.get(first.headers["location"], headers=headers).status_code == 200
        for _ in range(19):
            assert client.post("/runs", json={"condition": "asthma"}, headers=headers).status_code == 202
        assert client.post("/runs", json={"condition": "asthma"}, headers=headers).status_code == 429
        assert client.post("/runs", json=request, headers=headers).json() == first.json()
        queue = RunQueue(tmp_path / "runs.sqlite")
        claim = queue.claim()
        assert claim.id == request["requestId"]
        assert queue.record_stage(claim, "trial_search")
        replay = client.post("/runs", json=request, headers=headers)
        assert replay.status_code == 202
        assert replay.json()["stage"] == "trial_search"
        assert 0 < replay.json()["estimatedSecondsRemaining"] < first.json()["estimatedSecondsRemaining"]


def test_reclaimed_run_reuses_checkpoint_and_rejects_old_worker(monkeypatch, tmp_path):
    queue = RunQueue(tmp_path / "runs.sqlite")
    now = 1000
    monkeypatch.setattr("briefing.queue.time.time", lambda: now)
    run = queue.enqueue()
    original = queue.claim()
    assert queue.claim() is None
    assert queue.save_checkpoint(original, '{"captured":true}')
    assert queue.record_stage(original, "validate_brief")
    assert queue.read(run.id).stage == "validate_brief"
    now += 181
    assert queue.read(run.id).stage is None
    assert queue.read(run.id).estimatedSecondsRemaining is None
    recovered = queue.claim()
    assert recovered.id == run.id
    assert recovered.checkpoint == '{"captured":true}'
    assert not queue.record_stage(original, "trial_search")
    assert queue.read(run.id).stage is None
    assert queue.record_stage(recovered, "validate_brief")
    assert not queue.finish(original, None)
    assert queue.finish(recovered, None)
    assert queue.read(run.id).status == "failed"
    assert queue.read(run.id).stage is None


def test_pre_stage_database_keeps_existing_runs(tmp_path):
    path = tmp_path / "runs.sqlite"
    run_id = str(uuid4())
    with sqlite3.connect(path) as db:
        db.execute("""
            CREATE TABLE runs (
                id TEXT PRIMARY KEY, created REAL NOT NULL, status TEXT NOT NULL DEFAULT 'queued',
                attempts INTEGER NOT NULL DEFAULT 0, token TEXT, lease REAL,
                checkpoint TEXT, brief TEXT, county_fips TEXT
            )
        """)
        db.execute("INSERT INTO runs (id, created) VALUES (?, 1)", (run_id,))
    queue = RunQueue(path)
    assert queue.read(run_id).stage is None
    claim = queue.claim()
    assert claim.id == run_id
    assert queue.record_stage(claim, "guidelines")
    assert queue.read(run_id).stage == "guidelines"


def test_workflow_reports_work_at_execution_boundaries_and_skips_saved_steps(monkeypatch, empty_public_sources):
    events = []

    def collect_public(profile):
        assert events[-1] == "guidelines"
        return empty_public_sources(profile)

    def select(_profile):
        assert events[-1] == "prepare_trial_search"
        return SearchArgs(condition="Asthma", population="adult-inclusive"), "empty"

    def search(_arguments, _profile):
        assert events[-1] == "trial_search"
        return RegistryResult(trials=[], retrievedAt=datetime.now(timezone.utc), mode="live")

    def persist(value):
        assert events[-1] == "community_burden"
        checkpoints.append(Checkpoint.model_validate_json(value))
        return True

    def report(stage):
        events.append(stage)
        return True

    checkpoints = []
    monkeypatch.setattr("briefing.workflow.select_search", select)
    monkeypatch.setattr("briefing.workflow.search_clinical_trials", search)
    monkeypatch.setattr("briefing.workflow.county_burden", lambda _fips, _measure: Burden(status="no_coverage"))
    graph = build_workflow(lambda: None, persist, "26163", collect_public=collect_public, record_stage=report)
    graph.invoke({"checkpoint": None})
    assert events == ["guidelines", "prepare_trial_search", "trial_search", "community_burden", "validate_brief"]
    events.clear()
    graph.invoke({"checkpoint": checkpoints[0]})
    assert events == ["validate_brief"]


def test_missing_guidance_is_explicit_and_other_sections_survive(monkeypatch, empty_public_sources):
    monkeypatch.setattr("briefing.workflow.guideline_pack", lambda _: [])

    def search(_arguments, _profile):
        return RegistryResult(
            trials=[], retrievedAt=datetime.now(timezone.utc), mode="live", candidates=2,
        )

    monkeypatch.setattr("briefing.workflow.search_clinical_trials", search)
    monkeypatch.setattr("briefing.workflow.select_search", lambda _profile: (
        SearchArgs(condition="Asthma", population="adult-inclusive"), "failed",
    ))
    brief = build_workflow(lambda: None, lambda _: True, collect_public=empty_public_sources).invoke({"checkpoint": None})["brief"]
    assert brief.sections.standardOfCare.status == "insufficient_evidence"
    assert brief.sections.standardOfCare.claims == []
    assert brief.sections.emergingTreatments.status == "no_matches"
    assert brief.approval.citationId in brief.evidence
    data = brief.model_dump()
    data["evidence"] = {}
    with pytest.raises(ValidationError):
        Brief.model_validate(data)


@pytest.mark.parametrize(("status", "expected"), [(200, "no_coverage"), (503, "unavailable")])
def test_cdc_differentiates_no_coverage_from_provider_failure(monkeypatch, status, expected):
    def empty_or_failed(url, **_):
        return httpx.Response(status, request=httpx.Request("GET", url), json=[])

    monkeypatch.setattr("briefing.burden.httpx.get", empty_or_failed)
    assert county_burden("42101").status == expected
