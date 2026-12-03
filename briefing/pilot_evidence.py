"""Authored pilot summaries with exact source locations. No guide text is vendored."""

from datetime import datetime, timezone

from briefing.contracts import CareClaim, Evidence, EvidenceField

CHECKED_AT = datetime(2026, 12, 3, 22, 43, tzinfo=timezone.utc)
VA_DOD = "https://www.healthquality.va.gov/HEALTHQUALITY/guidelines/CD/copd/COPD-CPG_2026-CPG_final_20261007.pdf"
VA_DOD_TITLE = "2026 VA/DoD guideline for the management of COPD"
VA_DOD_PUBLISHER = "U.S. Departments of Veterans Affairs and Defense"
AHA = "https://professional.heart.org/en/-/media/832EA0F4E73948848612F228F7FA2D35.pdf"
ADA = "https://diabetesjournals.org/care/article/49/Supplement_1/S183/163934"
ADA_TITLE = "2026 Standards of Care in Diabetes · Pharmacologic Approaches to Glycemic Treatment"
KDIGO = "https://kdigo.org/wp-content/uploads/2024/03/KDIGO-2024-CKD-Guideline.pdf"
KDIGO_TITLE = "KDIGO 2024 guideline for the evaluation and management of chronic kidney disease"
JARDIANCE = "https://www.accessdata.fda.gov/drugsatfda_docs/label/2025/204629s063lbl.pdf#page=3"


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
    "type-2-diabetes": (
        summary(
            "ada-2026-t2d-treatment-selection", ADA_TITLE, "American Diabetes Association",
            "Section 9 · Treatment of adults with type 2 diabetes", "2026 edition", ADA,
            "Adults with type 2 diabetes.",
            "The ADA recommends choosing glucose-lowering therapy around the person's treatment goals, coexisting conditions, hypoglycemia risk, treatment burden, and preferences.",
        ),
        summary(
            "ada-2026-t2d-self-management", ADA_TITLE, "American Diabetes Association",
            "Section 9 · Treatment of adults with type 2 diabetes", "2026 edition", ADA,
            "Adults with type 2 diabetes.",
            "The ADA places healthy lifestyle habits and diabetes self-management education and support alongside medication management.",
        ),
    ),
    "ckd": (
        summary(
            "kdigo-2024-ckd-sglt2", KDIGO_TITLE, "Kidney Disease: Improving Global Outcomes",
            "Section 3.7 · Recommendation 3.7.2", "2024 edition", KDIGO + "#page=103",
            "Adults with CKD and heart failure, or with eGFR of at least 20 mL/min/1.73 m² and urine albumin-to-creatinine ratio of at least 200 mg/g.",
            "The international KDIGO guideline recommends an SGLT2 inhibitor for adults with CKD who meet its kidney function and albuminuria thresholds, or who have heart failure regardless of albuminuria.",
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
    "type-2-diabetes": (
        "fda-nda204629-s063-t2d", "Jardiance (empagliflozin)", "NDA 204629/S-063 · Indications and Usage, §1",
        "Label revised October 2025", JARDIANCE,
        "FDA labeling for Jardiance (empagliflozin) includes improving glycemic control alongside diet and exercise in type 2 diabetes. For this use it is not recommended when eGFR is below 30 mL/min/1.73 m².",
    ),
    "ckd": (
        "fda-nda204629-s063-ckd", "Jardiance (empagliflozin)", "NDA 204629/S-063 · Indications and Usage, §1",
        "Label revised October 2025", JARDIANCE,
        "FDA labeling for Jardiance (empagliflozin) covers adults with CKD at risk of progression to reduce sustained kidney function decline, kidney failure, cardiovascular death, and hospitalization. See the label for limits on use, including in polycystic kidney disease.",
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
