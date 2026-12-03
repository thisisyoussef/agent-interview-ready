import json
import sqlite3
from datetime import date, datetime, timezone
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from briefing import workflow
from briefing.api import app
from briefing.conditions import PROFILES
from briefing.contracts import ASTHMA_SCOPE, Brief, RegistryResult, SearchArgs, Trial
from briefing.evidence import approval_evidence, guideline_pack
from briefing.queue import RunQueue
from briefing.registry import normalize

NOW = datetime.now(timezone.utc)


def test_catalog_resolves_aliases_and_requires_phenotype_selection(monkeypatch, tmp_path):
    monkeypatch.setenv("BRIEFING_STATE_DIR", str(tmp_path))
    with TestClient(app) as client:
        resolution = client.get("/conditions", params={"q": "heart failure"}).json()
        assert resolution["status"] == "needs_confirmation"
        assert {option["scope"]["conditionId"] for option in resolution["options"]} == {"hfpef", "hfref"}
        assert client.post("/runs", json={"condition": "heart failure"}).status_code == 422
        assert client.post("/runs", json={"conditionId": "hfpef", "population": "children"}).status_code == 422
        assert client.post("/runs", json={"conditionId": "hfpef", "condition": "Asthma"}).status_code == 422
        assert client.get("/conditions", params={"q": "What should I take for my COPD?"}).json()["status"] == "unresolved"
        assert client.get("/conditions", params={"q": "IPF"}).json()["options"][0]["coverage"] == "registry_only"
        assert len(client.get("/conditions").json()["options"]) == len(PROFILES)
        diabetes = client.get("/conditions", params={"q": "diabetes"}).json()
        assert diabetes["status"] == "needs_confirmation"
        assert {option["scope"]["conditionId"]: option["coverage"] for option in diabetes["options"]} == {
            "type-2-diabetes": "pilot", "type-1-diabetes": "registry_only",
        }
        for name, condition_id in [
            ("COPD", "copd"), ("adult asthma", "asthma"), ("HFpEF", "hfpef"),
            ("T2DM", "type-2-diabetes"), ("CKD", "ckd"), ("A-fib", "atrial-fibrillation"),
            ("Parkinson’s disease", "parkinsons"),
        ]:
            run = client.post("/runs", json={"condition": name})
            assert run.status_code == 202
            claim = RunQueue(tmp_path / "runs.sqlite").claim()
            assert claim.scope == PROFILES[condition_id].scope

        request_id = str(uuid4())
        first = client.post("/runs", json={"requestId": request_id, "conditionId": "ckd"})
        repeated = client.post("/runs", json={"requestId": request_id, "condition": "CKD"})
        conflict = client.post("/runs", json={"requestId": request_id, "conditionId": "copd"})
        assert first.status_code == repeated.status_code == 202
        assert first.json()["id"] == repeated.json()["id"] == request_id
        assert conflict.status_code == 409


def test_hosted_catalog_and_run_results_exclude_pilot_evidence(monkeypatch, tmp_path):
    monkeypatch.setenv("BRIEFING_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("BRIEFING_API_TOKEN", "hosted-check")
    headers = {"Authorization": "Bearer hosted-check"}
    profile = PROFILES["copd"]
    queue = RunQueue(tmp_path / "runs.sqlite")
    run = queue.enqueue(scope=profile.scope)
    claimed = queue.claim()
    guideline = guideline_pack("copd")[0]
    approval, fda = approval_evidence("copd")
    brief = Brief(
        condition=profile.scope.condition, scope=profile.scope, generatedAt=NOW, snapshotDate=NOW,
        care=None, additionalCare=[], approval=approval, trials=[],
        evidence={guideline.id: guideline, fda.id: fda}, registry="no_matches",
        activity={
            "tool": "search_clinical_trials", "selection": "default",
            "arguments": {"condition": profile.registry_query, "population": "adult-inclusive"},
            "candidates": 0, "registryProcessedAt": None,
        },
    )
    assert queue.finish(claimed, brief)
    assert queue.read(run.id).brief.evidence == brief.evidence
    with TestClient(app) as client:
        assert client.get("/conditions").status_code == 401
        catalog = client.get("/conditions", headers=headers).json()
        assert [option["scope"]["conditionId"] for option in catalog["options"]] == ["asthma"]
        for condition in ("COPD", "HFpEF", "T2DM", "CKD"):
            resolution = client.get("/conditions", params={"q": condition}, headers=headers)
            assert resolution.json() == {"status": "unresolved", "options": []}
            assert client.post("/runs", json={"condition": condition}, headers=headers).status_code == 422
        assert client.post("/runs", json={"conditionId": "copd"}, headers=headers).status_code == 422
        assert client.get(f"/runs/{run.id}", headers=headers).json() == {"detail": "Briefing run not found."}


def test_saved_results_and_reclaimed_checkpoints_are_scoped(monkeypatch, tmp_path):
    now = 200
    monkeypatch.setattr("briefing.queue.time.time", lambda: now)
    queue = RunQueue(tmp_path / "runs.sqlite")
    ipf = PROFILES["ipf"].scope
    asthma_run = queue.enqueue()
    asthma_claim = queue.claim()
    assert asthma_claim.id == asthma_run.id
    saved = RegistryResult(trials=[Trial(
        id="NCT90000001", name="Synthetic study", population="Adults with asthma",
        phases=["3"], status="Recruiting", date=date(2026, 12, 1), results="No results posted",
        sponsor="", collaborators=[], locations="Unknown",
    )], retrievedAt=NOW, mode="live")
    checkpoint = workflow.Checkpoint(
        guideline=[], registry=saved, arguments=SearchArgs(condition="Asthma", population="adult-inclusive"),
        selection="default",
    )
    assert queue.save_checkpoint(asthma_claim, checkpoint.model_dump_json())
    now += 181
    reclaimed = queue.claim()
    assert reclaimed.scope == ASTHMA_SCOPE
    assert reclaimed.checkpoint == checkpoint.model_dump_json()
    asthma = workflow.build_workflow(None, lambda: None, lambda _: True).invoke({"checkpoint": checkpoint})["brief"]
    assert queue.finish(reclaimed, asthma)
    assert queue.latest_live_registry() == saved
    assert queue.latest_live_registry(PROFILES["copd"].scope) is None
    assert queue.latest_live_registry(ipf) is None
    assert queue.latest_live_registry(ASTHMA_SCOPE.model_copy(update={"registryPolicyVersion": "future"})) is None
    with pytest.raises(ValueError, match="checkpoint scope"):
        workflow.build_workflow(None, lambda: None, lambda _: True, profile=PROFILES["copd"]).invoke(
            {"checkpoint": checkpoint}
        )


def test_existing_asthma_schema_migrates_without_losing_briefs(tmp_path):
    path = tmp_path / "legacy.sqlite"
    approval, fda = approval_evidence()
    baseline = Brief(
        generatedAt=NOW, snapshotDate=NOW, care=None, additionalCare=[], approval=approval,
        trials=[], evidence={fda.id: fda}, registry="no_matches",
        activity={
            "tool": "search_clinical_trials", "selection": "default",
            "arguments": {"condition": "Asthma", "population": "adult-inclusive"},
            "candidates": 0, "registryProcessedAt": None,
        },
    )
    payload = baseline.model_dump(mode="json", exclude={"sections", "scope", "careNote"})
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE runs (
                id TEXT PRIMARY KEY, created REAL, status TEXT DEFAULT 'queued',
                attempts INTEGER DEFAULT 0, token TEXT, lease REAL, checkpoint TEXT, brief TEXT,
                county_fips TEXT
            );
            INSERT INTO runs (id, created) VALUES ('old-queued', 1);
        """)
        db.execute("INSERT INTO runs (id, created, status, brief) VALUES ('old-completed', 0, 'completed', ?)",
                   (json.dumps(payload),))
    migrated = RunQueue(path)
    assert migrated.read("old-completed").brief == baseline
    assert migrated.claim().scope == ASTHMA_SCOPE


@pytest.mark.parametrize(
    ("condition_id", "publisher_fragment", "approval_fragment"),
    [("copd", "Veterans Affairs and Defense", "ensifentrine"), ("hfpef", "Heart Failure Society", "finerenone"),
     ("type-2-diabetes", "American Diabetes Association", "glycemic control"),
     ("ckd", "Kidney Disease: Improving Global Outcomes", "at risk of progression"),
     ("migraine", None, None), ("ipf", None, None)],
)
def test_worker_composes_only_condition_specific_evidence(monkeypatch, condition_id, publisher_fragment, approval_fragment):
    profile = PROFILES[condition_id]

    class Index:
        def retrieve(self):
            return guideline_pack(condition_id)

    monkeypatch.setattr(workflow, "select_search", lambda selected: (
        SearchArgs(condition=selected.registry_query, population="adult-inclusive"), "failed",
    ))

    def offline_registry(arguments, selected):
        assert selected is profile
        assert arguments.condition == profile.registry_query
        raise httpx.ReadTimeout("Synthetic provider outage")

    monkeypatch.setattr(workflow, "search_clinical_trials", offline_registry)
    brief = workflow.build_workflow(
        Index() if publisher_fragment else None, lambda: None, lambda _: True,
        county_fips="26163" if condition_id == "hfpef" else None, profile=profile,
    ).invoke({})["brief"]
    assert brief.scope == profile.scope
    assert brief.sections.emergingTreatments.status == "outage"
    if publisher_fragment:
        assert publisher_fragment in brief.evidence[brief.care.citationId].publisher
        assert approval_fragment in brief.approval.text
    else:
        assert brief.sections.standardOfCare.status == "unavailable"
        assert brief.sections.regulatoryEvidence is None
    if condition_id == "hfpef":
        assert brief.burden.status == "no_coverage"
        assert brief.burden.evidence is None


def test_hfpef_trial_requires_preserved_ejection_fraction_in_scope():
    protocol = {
        "identificationModule": {"nctId": "NCT90000003", "briefTitle": "A pacing study in people with HFrEF"},
        "conditionsModule": {"conditions": ["Heart Failure"]},
        "eligibilityModule": {"stdAges": ["ADULT"]},
        "designModule": {"designInfo": {"primaryPurpose": "TREATMENT"}, "phases": ["NA"]},
        "armsInterventionsModule": {
            "armGroups": [{"type": "EXPERIMENTAL", "label": "Pacing"}],
            "interventions": [{"type": "DEVICE", "name": "Pacing device", "armGroupLabels": ["Pacing"]}],
        },
    }
    hfpef = PROFILES["hfpef"]
    assert normalize({"protocolSection": protocol}, hfpef) is None
    protocol["identificationModule"]["briefTitle"] = "A pacing study in people with HFpEF"
    trial = normalize({"protocolSection": protocol}, hfpef)
    assert trial.phaseNotApplicable
    assert trial.phases == []


def test_diabetes_registry_matching_keeps_subtypes_separate():
    profile = PROFILES["type-2-diabetes"]
    assert profile.matches_study("Study in type 2 diabetes", ["Type 2 Diabetes Mellitus"])
    assert not profile.matches_study("Study in type 1 diabetes", ["Type 2 Diabetes Mellitus"])
    assert not profile.matches_study("Study in type 2 diabetes", ["Type 1 Diabetes Mellitus"])
