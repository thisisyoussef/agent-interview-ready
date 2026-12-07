"""County-level adult asthma context from the pinned CDC PLACES release."""

from datetime import datetime, timezone

import httpx

from briefing.contracts import Burden, Evidence, EvidenceField, SourceResult
from briefing.source_http import get_source

DATASET = "https://data.cdc.gov/resource/swc5-untb.json"
SOURCE = "https://data.cdc.gov/500-Cities-Places/PLACES-Local-Data-for-Better-Health-County-Data-20/swc5-untb/data"


MEASURES = {"CASTHMA": "Current asthma among adults", "COPD": "COPD among adults"}


def county_burden(fips: str | None, measure: str | None = "CASTHMA") -> Burden:
    if fips is None:
        return Burden(status="not_requested", reason="Provide a county FIPS code to include CDC PLACES estimates.")
    if measure not in MEASURES:
        return Burden(status="no_coverage", fips=fips, reason="No county measure is configured for this condition.")
    timeout = 8
    try:
        return get_source(
            "cdc.places", DATASET, lambda response: decode_burden(response, fips, measure),
            params={"locationid": fips, "measureid": measure, "datavaluetypeid": "CrdPrv", "$limit": 2},
            inspect=lambda result: SourceResult(
                values=result.model_dump(mode="json", exclude={"evidence", "reason"}, exclude_none=True),
                citationIds=[result.evidence.id] if result.evidence else [],
            ),
            timeout_seconds=timeout,
            inputs={"dataset": "swc5-untb", "measure": measure, "estimate_type": "CrdPrv"},
            summarize=lambda result: {"estimate_status": result.status},
        )
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        return Burden(status="unavailable", fips=fips, reason="The CDC PLACES estimate could not be retrieved.")


def decode_burden(response: httpx.Response, fips: str, measure: str) -> Burden:
    rows = response.json()
    if not isinstance(rows, list):
        raise ValueError("Invalid CDC dataset response")
    if not rows:
        return Burden(status="no_coverage", fips=fips, reason="No county estimate is available for this condition in this CDC release.")
    if len(rows) != 1:
        raise ValueError("Expected a single county estimate in the pinned release")
    row = rows[0]
    if not isinstance(row, dict):
        raise ValueError("Invalid county estimate")
    if row.get("data_value") in (None, ""):
        return Burden(status="no_coverage", fips=fips, reason=row.get("data_value_footnote") or "CDC did not publish an estimate.")
    estimate = float(row["data_value"])
    low = float(row["low_confidence_limit"])
    high = float(row["high_confidence_limit"])
    if not 0 <= low <= estimate <= high <= 100 or row["data_value_unit"] != "%":
        raise ValueError("Invalid prevalence or confidence interval")
    location = f'{row["locationname"]}, {row["stateabbr"]}'
    return Burden(
        status="available", fips=fips, location=location, year=int(row["year"]),
        prevalence=estimate, lower95=low, upper95=high,
        evidence=Evidence(
            id=f"cdc-places-2025-{measure}-{fips}", kind="CDC evidence", title=MEASURES[measure],
            publisher="Centers for Disease Control and Prevention",
            location=f"PLACES 2025 county release · {location}", sourceDate=row["year"],
            retrievedAt=datetime.now(timezone.utc), url=SOURCE,
            fields=[
                EvidenceField(label="Measure", value="Modeled crude prevalence among adults"),
                EvidenceField(label="Estimate", value=f"{estimate}% (95% CI {low}–{high}%)"),
                *([EvidenceField(label="CDC note", value=row["data_value_footnote"])] if row.get("data_value_footnote") else []),
            ],
        ),
    )
