from datetime import datetime, timezone
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from briefing import public_evidence, source_http, workflow
from briefing.api import app
from briefing.conditions import lookup_profile
from briefing.contracts import Brief, RegistryResult
from briefing.queue import RunQueue
from briefing.worker import execute_claim

TERM = "Endometriosis"
NOW = datetime.now(timezone.utc)
SET_ID = "d6b380e2-9974-47ac-8756-dd9fea3f20d2"


@pytest.mark.parametrize(("term", "legacy_checkpoint"), [(TERM, False), ("Asthma", False), ("Asthma", True)])
def test_live_collection_creates_an_inspectable_pack_through_the_worker(monkeypatch, tmp_path, term, legacy_checkpoint):
    monkeypatch.setenv("BRIEFING_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("BRIEFING_API_TOKEN", "test-token")
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    headers = {"Authorization": "Bearer test-token"}
    calls = []

    def get(url, *, params, timeout):
        request = httpx.Request("GET", url, params=params)
        calls.append(request)
        if url == public_evidence.MEDLINEPLUS:
            return httpx.Response(200, request=request, text=f"""
                <nlmSearchResult><count>2</count><list><document><content name="healthTopic">
                <health-topic id="90" title="Ovarian cysts" url="https://medlineplus.gov/cysts.html"/>
                <health-topic id="91" title="{term}" url="https://medlineplus.gov/{term.lower()}.html">
                <full-summary>&lt;p&gt;An educational overview.&lt;/p&gt;
                &lt;h3&gt;What are the treatments?&lt;/h3&gt;&lt;p&gt;A published treatment overview.&lt;/p&gt;</full-summary>
                </health-topic></content></document></list></nlmSearchResult>
            """)
        if url.endswith("esearch.fcgi"):
            return httpx.Response(200, request=request, json={"esearchresult": {"idlist": ["12345", "67890"]}})
        if url.endswith("esummary.fcgi"):
            return httpx.Response(200, request=request, json={"result": {
                "uids": ["12345", "67890"],
                "12345": {"title": f"{term}: guidance for clinical practice", "pubtype": ["Practice Guideline"], "pubdate": "2026 Jan"},
                "67890": {"title": "Unrelated guideline", "pubtype": ["Practice Guideline"], "pubdate": "2026 Jan"},
            }})
        return httpx.Response(200, request=request, json={"results": [{
            "set_id": SET_ID, "effective_time": "20260201", "indications_and_usage": [f"Example brand is indicated for {term}."],
            "openfda": {"brand_name": ["Example brand"], "application_number": ["NDA999999"]},
        }]})

    monkeypatch.setattr(public_evidence.httpx, "get", get)
    post = Mock(side_effect=AssertionError("Evidence discovery must use source APIs"))
    monkeypatch.setattr(workflow.httpx, "post", post)
    monkeypatch.setattr(workflow, "select_search", lambda profile: (
        workflow.SearchArgs(condition=profile.registry_query, population="adult-inclusive"), "skipped",
    ))
    monkeypatch.setattr(workflow, "search_clinical_trials", lambda *_: RegistryResult(trials=[], retrievedAt=NOW, mode="live"))
    with TestClient(app) as client:
        scope = client.get("/conditions", params={"q": term}, headers=headers).json()["options"][0]["scope"]
        request = {"conditionId": scope["conditionId"]}
        if term == TERM:
            request["condition"] = scope["condition"]
        queued = client.post("/runs", json=request, headers=headers)
        assert queued.status_code == 202, queued.text
        assert calls == []
        queue = RunQueue(tmp_path / "runs.sqlite")
        claim = queue.claim()
        if legacy_checkpoint:
            previous = workflow.Checkpoint(
                guideline=[], registry=RegistryResult(trials=[], retrievedAt=NOW, mode="live"),
                arguments=workflow.SearchArgs(condition="Asthma", population="adult-inclusive"),
                selection="default", outcomes={"guidelineSearch": "empty"},
            )
            assert queue.save_checkpoint(claim, previous.model_dump_json())
            with queue.connection() as db:
                db.execute("UPDATE runs SET lease = 0")
            claim = queue.claim()
        trace = Mock()
        execute_claim(queue, claim, trace)
        payload = client.get(queued.headers["Location"], headers=headers).json()["brief"]
        pack = payload["sections"]["collectedEvidence"]
        assert sorted(request.url.path.rsplit("/", 1)[-1] for request in calls) == [
            "esearch.fcgi", "esummary.fcgi", "label.json", "query",
        ]
        captured = {call["operation"]: call for call in payload["activity"]["calls"]}
        assert len(captured) == 4
        requests_by_endpoint = {str(request.url.copy_with(query=None)): request for request in calls}
        for entry in captured.values():
            request = requests_by_endpoint[entry["request"]["endpoint"]]
            assert {name: str(value) for name, value in entry["request"]["parameters"].items()} == dict(request.url.params)
            assert entry["httpStatus"] == 200
            assert entry["attempt"] == 1
        assert captured["pubmed.search"]["result"]["values"]["pmids"] == ["12345", "67890"]
        assert captured["pubmed.summaries"]["result"]["citationIds"] == ["pubmed-12345"]
        assert captured["openfda.drug_labels"]["result"]["citationIds"] == [f"label-{SET_ID}"]
        assert "test-token" not in str(captured)
        assert pack["sources"] == {
            "healthTopics": {"status": "available", "citationIds": ["medlineplus-91"]},
            "practiceLiterature": {"status": "available", "citationIds": ["pubmed-12345"]},
            "drugLabels": {"status": "available", "citationIds": [f"label-{SET_ID}"]},
        }
        assert payload["evidence"]["medlineplus-91"]["fields"][1]["label"] == "Treatment section excerpt"
        assert payload["evidence"]["pubmed-12345"]["sourceDate"] == "2026 Jan"
        assert payload["evidence"][f"label-{SET_ID}"]["url"].startswith("https://dailymed.nlm.nih.gov/")
        assert bool(payload["sections"]["standardOfCare"]["claims"]) == (term == "Asthma")
        assert bool(payload["sections"]["regulatoryEvidence"]) == (term == "Asthma")
        assert set(payload["activity"]["outcomes"]).issuperset(pack["sources"])
        assert not {"queryEmbedding", "guidelineSearch"} & payload["activity"]["outcomes"].keys()
        post.assert_not_called()
        assert trace.create_run.called
        if term == TERM:
            assert term not in f"{trace.create_run.call_args_list} {trace.update_run.call_args_list}"
        assert queue.read(claim.id).brief.collectedPack.model_dump(mode="json") == pack

        payload["evidence"].pop("pubmed-12345")
        with pytest.raises(ValidationError, match="Missing Literature evidence"):
            Brief.model_validate(payload)


def test_pack_preserves_other_sources_after_provider_failure(monkeypatch):
    calls = []
    monkeypatch.setattr(source_http, "sleep", lambda _: None)

    def get(url, *, params, timeout):
        calls.append(url)
        request = httpx.Request("GET", url, params=params)
        if url == public_evidence.MEDLINEPLUS:
            return httpx.Response(503, request=request)
        if url == public_evidence.FDA:
            return httpx.Response(404, request=request, json={"error": {"code": "NOT_FOUND"}})
        return httpx.Response(200, request=request, json={"esearchresult": {"idlist": []}})

    monkeypatch.setattr(public_evidence.httpx, "get", get)
    with source_http.capture_source_calls() as captured:
        pack, evidence = public_evidence.collect_public_evidence(lookup_profile("Synthetic condition"))
    attempts = [entry for entry in captured if entry.operation == "medlineplus.health_topics"]
    assert [(entry.attempt, entry.httpStatus, entry.willRetry) for entry in attempts] == [(1, 503, True), (2, 503, False)]
    assert all(entry.result is None and entry.errorCode == "http_503" for entry in attempts)
    label_call = next(entry for entry in captured if entry.operation == "openfda.drug_labels")
    assert label_call.httpStatus == 404
    assert label_call.result.citationIds == []
    assert not evidence
    assert {key: result.status for key, result in pack.sources.items()} == {
        "healthTopics": "failed", "practiceLiterature": "empty", "drugLabels": "empty",
    }
    assert calls.count(public_evidence.MEDLINEPLUS) == 2
    assert calls.count(public_evidence.FDA) == 1
    assert len(calls) == 4


def test_drug_label_search_accepts_a_possessive_eponym_without_loosening_indication_matching(monkeypatch):
    def get(url, *, params, timeout):
        request = httpx.Request("GET", url, params=params)
        assert '"Friedreich ataxia"' in params["search"]
        assert '"Friedreich\'s ataxia"' in params["search"]
        return httpx.Response(200, request=request, json={"results": [
            {"indications_and_usage": ["The drug is not indicated for Friedreich ataxia."]},
            {"indications_and_usage": ["The drug is indicated for a related condition. Friedreich ataxia was excluded."]},
            {
                "set_id": SET_ID, "effective_time": "20260201",
                "indications_and_usage": ["The drug is indicated for Friedreich's ataxia in a stated population."],
                "openfda": {"brand_name": ["Example brand"], "application_number": ["NDA999999"]},
            },
        ]})

    monkeypatch.setattr(public_evidence.httpx, "get", get)
    result, = public_evidence.drug_labels("Friedreich ataxia", NOW)
    assert result.kind == "Drug label reference"
    assert result.fields[1].value == "The drug is indicated for Friedreich's ataxia in a stated population."
