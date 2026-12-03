"""Bounded ClinicalTrials.gov reader and adult-asthma shortlist projection."""

import re
from datetime import datetime, timezone

import httpx

from briefing.contracts import Evidence, EvidenceField, RegistryResult, SearchArgs, Trial
from briefing.evidence import FDA_INTERVENTIONS

BASE = "https://clinicaltrials.gov/api/v2"
PHASES = ("PHASE2", "PHASE3")
PAGE_SIZE = 25
PER_PHASE = 3


def normalize(record: dict) -> Trial | None:
    protocol = record["protocolSection"]
    study = protocol["identificationModule"]
    title = study["briefTitle"]
    design = protocol.get("designModule", {})
    eligibility = protocol.get("eligibilityModule", {})
    conditions = protocol.get("conditionsModule", {}).get("conditions", [])
    if (
        design.get("designInfo", {}).get("primaryPurpose") != "TREATMENT"
        or "ADULT" not in eligibility.get("stdAges", [])
        or not any(re.search(r"\basthma\b", condition, re.I) for condition in conditions)
        or not re.search(r"\basthma\b", title, re.I)
        or re.search(r"\b(pediatric|paediatric|children|overlap|rhinitis|propellant|healthy)\b", title, re.I)
    ):
        return None

    arms = protocol.get("armsInterventionsModule", {})
    experimental = {arm["label"] for arm in arms.get("armGroups", []) if arm.get("type") == "EXPERIMENTAL"}
    interventions = [
        item["name"] for item in arms.get("interventions", [])
        if item.get("type") in {"DRUG", "BIOLOGICAL"}
        and experimental.intersection(item.get("armGroupLabels", []))
        and not re.search(r"\b(placebo|standard of care)\b", item["name"], re.I)
    ]
    if len(set(interventions)) != 1:
        return None
    name = interventions[0]
    intervention_tokens = set(re.findall(r"[a-z0-9-]+", name.lower()))
    if intervention_tokens & FDA_INTERVENTIONS:
        return None

    status = protocol.get("statusModule", {})
    sponsors = protocol.get("sponsorCollaboratorsModule", {})
    lead = sponsors.get("leadSponsor", {}).get("name", "")
    countries = sorted({
        item["country"] for item in protocol.get("contactsLocationsModule", {}).get("locations", [])
        if item.get("country")
    })
    phases = [
        phase.removeprefix("PHASE") for phase in design.get("phases", [])
        if phase in {"PHASE1", "PHASE2", "PHASE3", "PHASE4"}
    ]
    mixed_ages = "CHILD" in eligibility["stdAges"]
    minimum_age = eligibility.get("minimumAge", "")
    age_summary = "Adults and participants under 18" if mixed_ages else "Adults"
    return Trial(
        id=study["nctId"], name=name,
        population=age_summary + (f" · minimum age {minimum_age.lower()}" if minimum_age else "")
        + " · " + ", ".join(conditions[:2]),
        phases=phases, status=status.get("overallStatus", "").replace("_", " ").capitalize(),
        date=status.get("lastUpdatePostDateStruct", {}).get("date"),
        sponsor=lead, collaborators=[item["name"] for item in sponsors.get("collaborators", [])],
        results="Results posted" if record.get("hasResults") is True else
        "No results posted" if record.get("hasResults") is False else "Results availability unknown",
        locations=", ".join(countries) or "Unknown",
    )


def search_clinical_trials(arguments: SearchArgs) -> RegistryResult:
    retrieved = datetime.now(timezone.utc)
    rows: dict[str, Trial] = {}
    seen_interventions: set[str] = set()
    registry_timestamp = None
    candidates = 0
    with httpx.Client(timeout=8, follow_redirects=True) as client:
        for phase in reversed(PHASES):
            response = client.get(f"{BASE}/studies", params={
                "query.cond": arguments.condition,
                "filter.advanced": f"AREA[StudyType]INTERVENTIONAL AND AREA[StdAge]ADULT AND AREA[Phase]{phase}",
                "filter.overallStatus": "RECRUITING,ACTIVE_NOT_RECRUITING",
                "sort": "LastUpdatePostDate:desc",
                "pageSize": PAGE_SIZE,
            })
            response.raise_for_status()
            studies = response.json()["studies"]
            candidates += len(studies)
            selected = 0
            for study in studies:
                trial = normalize(study)
                if trial is None or trial.id in rows or trial.name.casefold() in seen_interventions:
                    continue
                rows[trial.id] = trial
                seen_interventions.add(trial.name.casefold())
                selected += 1
                if selected == PER_PHASE:
                    break
        try:
            response = client.get(f"{BASE}/version", timeout=3)
            response.raise_for_status()
            registry_timestamp = response.json().get("dataTimestamp")
        except (httpx.HTTPError, ValueError):
            pass
    return RegistryResult(
        trials=list(rows.values()), retrievedAt=retrieved,
        registryProcessedAt=registry_timestamp, mode="live", candidates=candidates,
    )


def study_evidence(trial: Trial, registry: RegistryResult) -> Evidence:
    return Evidence(
        id=trial.id, kind="Study record evidence", title=trial.name,
        publisher="ClinicalTrials.gov", location=trial.id,
        sourceDate=trial.date.isoformat() if trial.date else "Unknown",
        retrievedAt=registry.retrievedAt, url=f"https://clinicaltrials.gov/study/{trial.id}",
        fields=[
            EvidenceField(label="Study population", value=trial.population),
            EvidenceField(label="Phase", value=" / ".join(trial.phases) or "Unknown"),
            EvidenceField(label="Registry status", value=trial.status or "Unknown"),
            EvidenceField(label="Results", value=trial.results),
            EvidenceField(label="Lead sponsor", value=trial.sponsor or "Unknown"),
            EvidenceField(label="Collaborators", value=", ".join(trial.collaborators) or "None listed"),
            EvidenceField(label="Countries listed", value=trial.locations),
        ],
    )
