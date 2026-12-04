"""Bounded ClinicalTrials.gov reader and adult-condition shortlist projection."""

import re
from datetime import datetime, timezone

import httpx

from briefing.contracts import Evidence, EvidenceField, Operation, OperationOutcome, RegistryResult, SearchArgs, SourceResult, Trial
from briefing.conditions import PROFILES, ConditionProfile
from briefing.source_http import EmptySourceResponse, get_source

BASE = "https://clinicaltrials.gov/api/v2"
PHASES: dict[str, Operation] = {"PHASE3": "phase3Search", "PHASE2": "phase2Search"}
PAGE_SIZE = 25
PER_PHASE = 3
LOOKUP_SHORTLIST = 8


def study_searches(profile: ConditionProfile) -> dict[str | None, Operation]:
    if profile.is_lookup:
        return {None: "conditionSearch"}
    return {**PHASES, "NA": "unphasedSearch"} if profile.include_unphased else PHASES


def normalize(record: dict, profile: ConditionProfile = PROFILES["asthma"]) -> Trial | None:
    protocol = record["protocolSection"]
    study = protocol["identificationModule"]
    title = study["briefTitle"]
    design = protocol.get("designModule", {})
    eligibility = protocol.get("eligibilityModule", {})
    ages = set(eligibility.get("stdAges", []))
    eligible_ages = {"ADULT", "OLDER_ADULT"} if profile.is_lookup else {"ADULT"}
    conditions = protocol.get("conditionsModule", {}).get("conditions", [])
    if (
        design.get("designInfo", {}).get("primaryPurpose") != "TREATMENT"
        or not ages.intersection(eligible_ages)
        or not profile.matches_study(title, conditions)
    ):
        return None

    arms = protocol.get("armsInterventionsModule", {})
    experimental = {arm["label"] for arm in arms.get("armGroups", []) if arm.get("type") == "EXPERIMENTAL"}
    types = {"DRUG", "BIOLOGICAL"}
    if profile.include_unphased:
        types.update({"DEVICE", "PROCEDURE", "BEHAVIORAL", "OTHER", "DIETARY_SUPPLEMENT"})
    interventions = [
        item["name"] for item in arms.get("interventions", [])
        if item.get("type") in types
        and experimental.intersection(item.get("armGroupLabels", []))
        and not re.search(r"\b(placebo|standard of care)\b", item["name"], re.I)
    ]
    if not interventions or (not profile.is_lookup and len(set(interventions)) != 1):
        return None
    name = interventions[0]
    intervention_tokens = set(re.findall(r"[a-z0-9-]+", name.lower()))
    if intervention_tokens.intersection(profile.approved_terms):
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
    mixed_ages = "CHILD" in ages
    minimum_age = eligibility.get("minimumAge", "")
    age_summary = "Adults and participants under 18" if mixed_ages else "Adults"
    if ages == {"OLDER_ADULT"}:
        age_summary = "Adults 65+"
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
        phaseNotApplicable="NA" in design.get("phases", []),
    )


def select_studies(
    response: httpx.Response, rows: dict[str, Trial], seen_interventions: set[str],
    profile: ConditionProfile, limit: int,
) -> tuple[dict[str, Trial], set[str], bool, int]:
    studies = response.json()["studies"]
    if not isinstance(studies, list):
        raise ValueError("Invalid study list")
    selected: dict[str, Trial] = {}
    selected_names: set[str] = set()
    has_eligible = False
    for study in studies:
        trial = normalize(study, profile)
        if trial is None:
            continue
        has_eligible = True
        name = trial.name.casefold()
        if trial.id in rows or trial.id in selected or name in seen_interventions or name in selected_names:
            continue
        selected[trial.id] = trial
        selected_names.add(name)
        if len(selected) == limit:
            break
    return selected, selected_names, has_eligible, len(studies)


def decode_version(response: httpx.Response) -> str:
    timestamp = response.json().get("dataTimestamp")
    if timestamp is None or (isinstance(timestamp, str) and not timestamp.strip()):
        raise EmptySourceResponse("No registry processing timestamp")
    if not isinstance(timestamp, str):
        raise ValueError("Invalid registry timestamp")
    return timestamp.strip()


def search_clinical_trials(arguments: SearchArgs, profile: ConditionProfile = PROFILES["asthma"]) -> RegistryResult:
    if arguments.condition != profile.registry_query:
        raise ValueError("Registry arguments differ from the confirmed condition scope")
    searches = study_searches(profile)
    retrieved = datetime.now(timezone.utc)
    rows: dict[str, Trial] = {}
    seen_interventions: set[str] = set()
    registry_timestamp = None
    candidates = 0
    outcomes: dict[Operation, OperationOutcome] = {}
    studies_timeout, version_timeout = 8, 3
    with httpx.Client(timeout=studies_timeout, follow_redirects=True) as client:
        for phase, operation in searches.items():
            shortlist_limit = LOOKUP_SHORTLIST if phase is None else 2 if phase == "NA" else PER_PHASE
            params = {
                "query.cond": arguments.condition,
                "filter.advanced": "AREA[StudyType]INTERVENTIONAL",
                "filter.overallStatus": "RECRUITING,ACTIVE_NOT_RECRUITING",
                "pageSize": PAGE_SIZE,
            }
            if phase is None:
                params["filter.advanced"] += " AND (AREA[StdAge]ADULT OR AREA[StdAge]OLDER_ADULT)"
                params["filter.overallStatus"] += ",NOT_YET_RECRUITING"
            else:
                params["filter.advanced"] += f" AND AREA[StdAge]ADULT AND AREA[Phase]{phase}"
                params["sort"] = "LastUpdatePostDate:desc"
            try:
                selected, selected_names, has_eligible, page_count = get_source(
                    f"clinicaltrials.studies.{phase.lower() if phase else 'condition'}",
                    f"{BASE}/studies",
                    lambda response: select_studies(response, rows, seen_interventions, profile, shortlist_limit),
                    get=client.get, params=params, timeout_seconds=studies_timeout,
                    inspect=lambda page: SourceResult(
                        values={"candidateCount": page[3], "eligibleStudyFound": page[2], "shortlistedCount": len(page[0])},
                        citationIds=list(page[0]),
                    ),
                    inputs={"phase": phase, "page_size": PAGE_SIZE, "shortlist_limit": shortlist_limit},
                    summarize=lambda page: {
                        "candidate_count": page[3], "has_eligible_study": page[2], "selected_count": len(page[0]),
                    },
                )
            except (httpx.HTTPError, ValueError):
                outcomes[operation] = "failed"
                continue

            candidates += page_count
            outcomes[operation] = "available" if has_eligible else "empty"
            rows.update(selected)
            seen_interventions.update(selected_names)

        try:
            registry_timestamp = get_source(
                "clinicaltrials.version",
                f"{BASE}/version", decode_version, get=client.get, timeout_seconds=version_timeout,
                inspect=lambda timestamp: SourceResult(values={"dataTimestamp": timestamp}),
                summarize=lambda _: {"registry_timestamp_present": True},
            )
        except EmptySourceResponse:
            outcomes["registryVersion"] = "empty"
        except (httpx.HTTPError, ValueError):
            outcomes["registryVersion"] = "failed"
        else:
            outcomes["registryVersion"] = "available"

    search_failed = any(outcomes[operation] == "failed" for operation in searches.values())
    return RegistryResult(
        trials=list(rows.values()), retrievedAt=retrieved, registryProcessedAt=registry_timestamp,
        mode=("partial" if rows else "unavailable") if search_failed else "live",
        candidates=candidates, outcomes=outcomes,
    )


def study_evidence(trial: Trial, registry: RegistryResult) -> Evidence:
    return Evidence(
        id=trial.id, kind="Study record evidence", title=trial.name,
        publisher="ClinicalTrials.gov", location=trial.id,
        sourceDate=trial.date.isoformat() if trial.date else "Unknown",
        retrievedAt=registry.retrievedAt, url=f"https://clinicaltrials.gov/study/{trial.id}",
        fields=[
            EvidenceField(label="Study population", value=trial.population),
            EvidenceField(label="Phase", value=" / ".join(trial.phases) or ("Not applicable" if trial.phaseNotApplicable else "Unknown")),
            EvidenceField(label="Registry status", value=trial.status or "Unknown"),
            EvidenceField(label="Results", value=trial.results),
            EvidenceField(label="Lead sponsor", value=trial.sponsor or "Unknown"),
            EvidenceField(label="Collaborators", value=", ".join(trial.collaborators) or "None listed"),
            EvidenceField(label="Countries listed", value=trial.locations),
        ],
    )
