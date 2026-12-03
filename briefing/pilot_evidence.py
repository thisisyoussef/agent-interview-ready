"""Authored pilot summaries with exact source locations. No guide text is vendored."""

from datetime import datetime, timezone

from briefing.contracts import CareClaim, Evidence, EvidenceField

CHECKED_AT = datetime(2026, 12, 3, 22, 43, tzinfo=timezone.utc)
VA_DOD = "https://www.healthquality.va.gov/HEALTHQUALITY/guidelines/CD/copd/COPD-CPG_2026-CPG_final_20261007.pdf"
VA_DOD_TITLE = "2026 VA/DoD guideline for the management of COPD"
VA_DOD_PUBLISHER = "U.S. Departments of Veterans Affairs and Defense"
AHA = "https://professional.heart.org/en/-/media/832EA0F4E73948848612F228F7FA2D35.pdf"


def summary(source_id: str, title: str, publisher: str, location: str, date: str,
            url: str, population: str, text: str) -> Evidence:
    return Evidence(
        id=source_id, kind="Guideline evidence", title=title, publisher=publisher, location=location,
        sourceDate=date, retrievedAt=CHECKED_AT, url=url,
        fields=[
            EvidenceField(label="Applicable population", value=population),
            EvidenceField(label="Reviewed summary", value=text),
        ],
    )


PILOT_GUIDELINES = {
    "copd": (
        summary(
            "va-dod-2026-copd-dual-therapy", VA_DOD_TITLE, VA_DOD_PUBLISHER,
            "Stable COPD · recommendation 8, p. 39", "September 2026 guideline", VA_DOD + "#page=39",
            "Adults in the VA/DoD guideline with stable COPD and moderate to severe symptoms.",
            "For stable COPD with moderate to severe symptoms, the VA/DoD guideline recommends starting with two classes of long-acting bronchodilator rather than one.",
        ),
        summary(
            "va-dod-2026-copd-rehab", VA_DOD_TITLE, VA_DOD_PUBLISHER,
            "Rehabilitation · recommendation 17, p. 52", "September 2026 guideline", VA_DOD + "#page=52",
            "Adults with stable, symptomatic COPD receiving medication, or adults recently hospitalized for a COPD flare.",
            "The VA/DoD guideline recommends offering pulmonary rehabilitation for persistent symptoms during stable treatment and after hospitalization for a COPD flare.",
        ),
    ),
    "hfpef": (
        summary(
            "aha-acc-hfsa-2022-hfpef-sglt2", "2022 AHA/ACC/HFSA guideline for the management of heart failure",
            "American Heart Association, American College of Cardiology, and Heart Failure Society of America",
            "HF with preserved ejection fraction · recommendation 2", "April 2022 guideline", AHA + "#page=111",
            "Adults with heart failure with preserved ejection fraction.",
            "The U.S. guideline gives SGLT2 inhibitors a class 2a recommendation in HFpEF to help reduce heart-failure hospitalizations and cardiovascular mortality.",
        ),
        summary(
            "aha-acc-hfsa-2022-hfpef-bp", "2022 AHA/ACC/HFSA guideline for the management of heart failure",
            "American Heart Association, American College of Cardiology, and Heart Failure Society of America",
            "HF with preserved ejection fraction · recommendation 1", "April 2022 guideline", AHA + "#page=111",
            "Adults with HFpEF and hypertension.",
            "For adults with HFpEF and hypertension, the U.S. guideline recommends adjusting blood-pressure treatment to reach the targets in hypertension guidelines.",
        ),
    ),
}

PILOT_APPROVALS = {
    "copd": (
        "fda-nda217389-copd", "Ohtuvayre (ensifentrine)", "NDA 217389 · Indications and Usage, §1",
        "Initial U.S. approval June 26, 2024",
        "https://www.accessdata.fda.gov/drugsatfda_docs/label/2024/217389s000lbl.pdf#page=2",
        "FDA labeling for Ohtuvayre (ensifentrine) covers maintenance treatment of COPD in adults.",
    ),
    "hfpef": (
        "fda-nda215341-s009-hf", "Kerendia (finerenone)", "NDA 215341/S-009 · Indications and Usage, §1",
        "Indication revision July 2025",
        "https://www.accessdata.fda.gov/drugsatfda_docs/label/2025/215341s009lbl.pdf#page=1",
        "FDA labeling for Kerendia (finerenone) covers adults with heart failure and left ventricular ejection fraction of at least 40% to reduce cardiovascular death, heart-failure hospitalization, and urgent heart-failure visits. This indication includes HFpEF and extends to other eligible patients.",
    ),
}


def pilot_approval(condition_id: str) -> tuple[CareClaim, Evidence] | None:
    values = PILOT_APPROVALS.get(condition_id)
    if values is None:
        return None
    source_id, title, location, date, url, text = values
    return CareClaim(text=text, citationId=source_id), Evidence(
        id=source_id, kind="FDA evidence", title=title, publisher="U.S. Food and Drug Administration",
        location=location, sourceDate=date, retrievedAt=CHECKED_AT, url=url,
        fields=[
            EvidenceField(label="Jurisdiction", value="United States"),
            EvidenceField(label="FDA indication summary", value=text),
        ],
    )
