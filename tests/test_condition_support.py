import json
import sqlite3
from datetime import date, datetime, timezone
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from briefing import registry, source_http, workflow
from briefing import worker
from briefing.api import app
from briefing.conditions import PROFILES
from briefing.contracts import ASTHMA_SCOPE, Brief, RegistryResult, SearchArgs, Trial
from briefing.evidence import approval_evidence, guideline_pack
from briefing.queue import RunQueue
from briefing.registry import normalize
from briefing.worker import execute_claim

NOW = datetime.now(timezone.utc)


def test_catalog_resolves_aliases_and_requires_phenotype_selection(monkeypatch, tmp_path):
    monkeypatch.setenv("BRIEFING_STATE_DIR", str(tmp_path))
    with TestClient(app) as client:
        resolution = client.get("/conditions", params={"q": "heart failure"}).json()
        assert resolution["status"] == "needs_confirmation"
        assert {option["scope"]["conditionId"] for option in resolution["options"][:2]} == {"hfpef", "hfref"}
        broad = resolution["options"][2]["scope"]
        assert broad["conditionId"].startswith("lookup-")
        assert broad["condition"] == "heart failure"
        assert client.post("/runs", json={"condition": "heart failure"}).status_code == 422
        assert client.post("/runs", json={"conditionId": "hfpef", "population": "children"}).status_code == 422
        assert client.post("/runs", json={"conditionId": "hfpef", "condition": "Asthma"}).status_code == 422
        assert client.get("/conditions", params={"q": "What should I take for my COPD?"}).json()["status"] == "unresolved"
        assert client.get("/conditions", params={"q": "IPF"}).json()["options"][0]["coverage"] == "live_sources"
        assert len(client.get("/conditions").json()["options"]) == len(PROFILES)
        diabetes = client.get("/conditions", params={"q": "diabetes"}).json()
        assert diabetes["status"] == "needs_confirmation"
        assert {option["scope"]["conditionId"]: option["coverage"] for option in diabetes["options"][:2]} == {
            "type-2-diabetes": "pilot", "type-1-diabetes": "live_sources",
        }
        assert diabetes["options"][2]["scope"]["condition"] == "diabetes"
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
        assert len(catalog["options"]) == len(PROFILES)
        assert [option["scope"]["conditionId"] for option in catalog["options"] if option["coverage"] == "pilot"] == ["asthma"]
        for condition in ("COPD", "HFpEF", "T2DM", "CKD"):
            resolution = client.get("/conditions", params={"q": condition}, headers=headers)
            assert resolution.json()["status"] == "matched"
            option = resolution.json()["options"][0]
            assert option["coverage"] == "live_sources"
            assert option["scope"]["evidencePackVersion"] is None
            queued = client.post("/runs", json={"condition": condition}, headers=headers)
            assert queued.status_code == 202
            assert queue.claim().scope.evidencePackVersion is None
        assert client.post("/runs", json={"conditionId": "copd"}, headers=headers).status_code == 202
        assert client.get(f"/runs/{run.id}", headers=headers).json() == {"detail": "Briefing run not found."}

    # An existing local index cannot leak a guideline into a hosted trial brief.
    index = Mock()
    monkeypatch.setattr(workflow, "select_search", lambda selected: (
        SearchArgs(condition=selected.registry_query, population="adult-inclusive"), "skipped",
    ))
    monkeypatch.setattr(workflow, "search_clinical_trials", lambda *_: RegistryResult(
        trials=[], retrievedAt=NOW, mode="live",
    ))
    monkeypatch.setattr(worker, "collect_public_evidence", lambda _: (None, []))
    claim = queue.claim()
    execute_claim(queue, claim, {"copd": index}, None)
    assert queue.read(claim.id).brief.evidence == {}
    index.retrieve.assert_not_called()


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
        assert brief.sections.standardOfCare.status == "insufficient_evidence"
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


def test_open_search_requires_the_confirmed_name_and_matching_id(monkeypatch, tmp_path):
    monkeypatch.setenv("BRIEFING_STATE_DIR", str(tmp_path))
    with TestClient(app) as client:
        condition = "Sickle cell disease"
        resolution = client.get("/conditions", params={"q": f"  {condition}  "}).json()
        assert resolution["status"] == "needs_confirmation"
        option, = resolution["options"]
        assert option["coverage"] == "live_sources"
        assert option["scope"]["condition"] == condition
        assert not option["countyBurden"]
        condition_id = option["scope"]["conditionId"]
        assert client.get("/conditions", params={"q": condition.upper()}).json()["options"][0]["scope"]["conditionId"] == condition_id
        for payload in (
            {"conditionId": condition_id},
            {"condition": condition},
            {"conditionId": condition_id, "condition": "Endometriosis"},
            {"conditionId": condition_id, "condition": "I have sickle cell disease"},
        ):
            assert client.post("/runs", json=payload).status_code == 422
        for text in ("I have sickle cell disease", "Sickle cell disease, MRN 12345", 'Sickle cell" OR cancer'):
            assert client.get("/conditions", params={"q": text}).json() == {"status": "unresolved", "options": []}
        payload = {"condition": condition, "conditionId": condition_id, "requestId": str(uuid4())}
        first = client.post("/runs", json=payload)
        assert first.status_code == 202
        assert client.post("/runs", json=payload).json() == first.json()


@pytest.mark.parametrize(("scenario", "status"), [
    ("matches", "live"), ("empty", "no_matches"), ("outage", "outage"),
])
def test_hosted_open_search_from_api_to_worker(monkeypatch, tmp_path, scenario, status):
    monkeypatch.setenv("BRIEFING_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("BRIEFING_API_TOKEN", "hosted-check")
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setattr(source_http, "sleep", lambda _: None)
    headers = {"Authorization": "Bearer hosted-check"}
    condition = "Sickle cell disease"

    def study(nct_id, label, ages):
        return {"protocolSection": {
            "identificationModule": {"briefTitle": "A procedure for SCD", "nctId": nct_id},
            "conditionsModule": {"conditions": [label]},
            "designModule": {"designInfo": {"primaryPurpose": "TREATMENT"}, "phases": ["NA"]},
            "eligibilityModule": {"stdAges": ages},
            "armsInterventionsModule": {
                "armGroups": [{"type": "EXPERIMENTAL", "label": "Procedure"}],
                "interventions": [{"type": "PROCEDURE", "name": "Study Procedure", "armGroupLabels": ["Procedure"]}],
            },
            "sponsorCollaboratorsModule": {"leadSponsor": {"name": "Example institution"}},
        }}

    with TestClient(app) as client:
        scope = client.get("/conditions", params={"q": condition}, headers=headers).json()["options"][0]["scope"]
        queued = client.post("/runs", json={"conditionId": scope["conditionId"], "condition": condition}, headers=headers)
        assert queued.status_code == 202
        queue = RunQueue(tmp_path / "runs.sqlite")
        claim = queue.claim()
        calls = []

        def handle(request):
            if request.url.path.endswith("/version"):
                return httpx.Response(200, json={"dataTimestamp": "2026-12-03"})
            calls.append(request)
            assert request.url.params["query.cond"] == f'"{condition}"'
            assert "AREA[Phase]" not in request.url.params["filter.advanced"]
            if scenario == "outage":
                return httpx.Response(503)
            rows = [
                study("NCT90000005", "Sickle cell trait", ["ADULT"]),
                study("NCT90000006", condition, ["CHILD"]),
                study("NCT90000007", condition, ["OLDER_ADULT"]),
            ] if scenario == "matches" else []
            return httpx.Response(200, json={"studies": rows})

        provider = httpx.Client(transport=httpx.MockTransport(handle))
        with monkeypatch.context() as provider_patch:
            provider_patch.setattr(registry.httpx, "Client", lambda **_: provider)
            provider_patch.setattr(worker, "collect_public_evidence", lambda _: (None, []))
            model = Mock(side_effect=AssertionError("Open lookup must use the confirmed condition directly"))
            provider_patch.setattr(workflow.httpx, "post", model)
            trace = Mock()
            execute_claim(queue, claim, {}, trace)
        model.assert_not_called()
        assert len(calls) == (2 if scenario == "outage" else 1)
        assert trace.create_run.called
        trace_payload = f"{trace.create_run.call_args_list} {trace.update_run.call_args_list}"
        assert condition not in trace_payload
        assert scope["conditionId"] not in trace_payload
        result = client.get(queued.headers["Location"], headers=headers).json()["brief"]
        assert result["scope"] == scope
        assert result["sections"]["emergingTreatments"]["status"] == status
        assert result["sections"]["standardOfCare"]["status"] == "insufficient_evidence"
        assert result["sections"]["regulatoryEvidence"] is None
        if scenario == "matches":
            trial, = result["trials"]
            assert trial["id"] == "NCT90000007"
            assert trial["phaseNotApplicable"]
            assert result["evidence"][trial["id"]]["url"].endswith(trial["id"])
            assert result["sections"]["organizationsInvolved"]["organizations"][0]["roles"][0]["studyId"] == trial["id"]
        else:
            assert result["evidence"] == {}
