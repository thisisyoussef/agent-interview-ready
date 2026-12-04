"""Reviewed population-level summaries and a pinned FDA approval example."""

import os
from datetime import datetime, timezone

from briefing.contracts import CareClaim, Evidence, EvidenceField
from briefing.pilot_evidence import PILOT_GUIDELINES, pilot_approval

GUIDE = (
    "https://www.nhlbi.nih.gov/sites/default/files/publications/"
    "Asthma%20Clinicians%20Guide%20508_02-03-21.pdf"
)
FDA_URL = "https://www.fda.gov/drugs/drug-trials-snapshots/drug-trials-snapshots-exdensur"
REVIEWED_AT = datetime(2026, 12, 3, 22, 0, tzinfo=timezone.utc)

GUIDELINE_ENTRIES = [
    (
        "nhlbi-2020-steps-3-4", 4, "Steps 3–4 · persistent asthma",
        "People aged 12 and older with moderate to severe persistent asthma already taking low- or medium-dose inhaled corticosteroids. This brief covers the adults in that group.",
        "For moderate to severe persistent asthma, the NHLBI guide favors one inhaled corticosteroid–formoterol inhaler for both maintenance and symptom relief at steps 3–4.",
    ),
    (
        "nhlbi-2020-step-2", 4, "Step 2 · mild persistent asthma",
        "People aged 12 and older with mild persistent asthma. This brief covers the adults in that group.",
        "For mild persistent asthma, the guide describes daily inhaled corticosteroids with a separate reliever, or using an inhaled corticosteroid and a short-acting reliever together as needed.",
    ),
    (
        "nhlbi-2020-lama", 5, "Long-acting muscarinic antagonists",
        "People aged 12 and older with uncontrolled persistent asthma on a combination inhaled corticosteroid and long-acting beta agonist. This brief covers the adults in that group.",
        "For persistent asthma that remains uncontrolled on combination controller treatment, the guide describes adding a long-acting muscarinic antagonist as a conditional option.",
    ),
]


def guideline_pack(condition_id: str = "asthma") -> list[Evidence]:
    if condition_id != "asthma":
        return list(PILOT_GUIDELINES.get(condition_id, ()))
    return [
        Evidence(
            id=source_id, kind="Guideline evidence",
            title="2020 Focused Updates to the Asthma Management Guidelines",
            publisher="National Heart, Lung, and Blood Institute",
            location=f"Clinician’s Guide, p. {page} · {section}",
            sourceDate="December 2020 edition", retrievedAt=REVIEWED_AT,
            url=f"{GUIDE}#page={page}",
            fields=[
                EvidenceField(label="Applicable population", value=population),
                EvidenceField(label="Reviewed summary", value=summary),
            ],
        )
        for source_id, page, section, population, summary in GUIDELINE_ENTRIES
    ]


def approval_evidence(condition_id: str = "asthma") -> tuple[CareClaim, Evidence] | None:
    if condition_id != "asthma":
        return pilot_approval(condition_id)
    text = (
        "The FDA approved Exdensur (depemokimab-ulaa) as add-on maintenance "
        "treatment for severe asthma with an eosinophilic phenotype in people "
        "aged 12 and older, including adults."
    )
    source = Evidence(
        id="fda-bla761458-asthma", kind="FDA evidence", title="Exdensur (depemokimab-ulaa)",
        publisher="U.S. Food and Drug Administration",
        location="Drug Trials Snapshot · BLA 761458",
        sourceDate="Approved December 16, 2025", retrievedAt=REVIEWED_AT, url=FDA_URL,
        fields=[
            EvidenceField(label="Jurisdiction", value="United States"),
            EvidenceField(label="FDA indication summary", value=text),
        ],
    )
    return CareClaim(text=text, citationId=source.id), source


def ollama_url() -> str:
    return os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")


def ollama_thread_options() -> dict[str, int]:
    threads = os.getenv("BRIEFING_OLLAMA_THREADS")
    return {"num_thread": int(threads)} if threads else {}
