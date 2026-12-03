from datetime import datetime, timezone
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from briefing.api import app
from briefing.burden import county_burden
from briefing.contracts import Brief, RegistryResult, SearchArgs
from briefing.queue import RunQueue
from briefing.workflow import build_workflow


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


def test_reclaimed_run_reuses_checkpoint_and_rejects_old_worker(monkeypatch, tmp_path):
    queue = RunQueue(tmp_path / "runs.sqlite")
    now = 1000
    monkeypatch.setattr("briefing.queue.time.time", lambda: now)
    run = queue.enqueue()
    original = queue.claim()
    assert queue.claim() is None
    assert queue.save_checkpoint(original, '{"captured":true}')
    now += 181
    recovered = queue.claim()
    assert recovered.id == run.id
    assert recovered.checkpoint == '{"captured":true}'
    assert not queue.finish(original, None)
    assert queue.finish(recovered, None)
    assert queue.read(run.id).status == "failed"


def test_missing_guidance_is_explicit_and_other_sections_survive(monkeypatch):
    class MissingIndex:
        def retrieve(self):
            raise RuntimeError("index unavailable")

    def search(_arguments, _profile):
        return RegistryResult(
            trials=[], retrievedAt=datetime.now(timezone.utc), mode="live", candidates=2,
        )

    monkeypatch.setattr("briefing.workflow.search_clinical_trials", search)
    monkeypatch.setattr("briefing.workflow.select_search", lambda _profile: (
        SearchArgs(condition="Asthma", population="adult-inclusive"), "default",
    ))
    brief = build_workflow(MissingIndex(), lambda: None, lambda _: True).invoke({"checkpoint": None})["brief"]
    assert brief.sections.standardOfCare.status == "unavailable"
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
