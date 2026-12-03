"""Local condition terminology and approved registry queries for adult briefs."""

import os
import re
from dataclasses import dataclass

from briefing.contracts import ASTHMA_SCOPE, ConditionScope


@dataclass(frozen=True)
class ConditionProfile:
    scope: ConditionScope
    aliases: tuple[str, ...]
    registry_query: str
    registry_pattern: str
    exclude_title: str = r"\b(pediatric|paediatric|children|healthy)\b"
    approved_terms: tuple[str, ...] = ()
    burden_measure: str | None = None
    include_unphased: bool = True

    def matches_study(self, title: str, conditions: list[str]) -> bool:
        def match(text: str) -> bool:
            return re.search(self.registry_pattern, text, re.I) is not None

        if re.search(self.exclude_title, title, re.I):
            return False
        if any(map(match, conditions)):
            return match(title)
        # The registry may file a subtype study under its parent disease. Require
        # an explicit subtype in the title and an actual heart-failure condition.
        return (
            self.scope.conditionId in {"hfpef", "hfref"}
            and match(title)
            and any(re.search(r"\bheart failure\b", item, re.I) for item in conditions)
        )


def treatment_profile(condition_id: str, name: str, pattern: str,
                      aliases: tuple[str, ...] = (), *, pack: str | None = None,
                      approved: tuple[str, ...] = ()) -> ConditionProfile:
    return ConditionProfile(
        scope=ConditionScope(
            conditionId=condition_id, condition=name, registryPolicyVersion="adult-treatment-1",
            evidencePackVersion=pack,
        ),
        aliases=(name.casefold(), *aliases),
        registry_query=name,
        registry_pattern=pattern,
        approved_terms=approved,
    )


PROFILES = {
    "asthma": ConditionProfile(
        scope=ASTHMA_SCOPE,
        aliases=("asthma", "adult asthma", "bronchial asthma"),
        registry_query="Asthma",
        registry_pattern=r"\basthma\b",
        exclude_title=r"\b(pediatric|paediatric|children|overlap|rhinitis|propellant|healthy)\b",
        approved_terms=("depemokimab", "depemokimab-ulaa", "exdensur", "gsk3511294"),
        burden_measure="CASTHMA",
        include_unphased=False,
    ),
    "copd": ConditionProfile(
        scope=ConditionScope(
            conditionId="copd", condition="COPD", registryPolicyVersion="adult-treatment-1",
            evidencePackVersion="va-dod-2026-fda-1",
        ),
        aliases=("copd", "adult copd", "chronic obstructive pulmonary disease"),
        registry_query="Chronic Obstructive Pulmonary Disease",
        registry_pattern=r"\b(?:COPD|chronic obstructive pulmonary disease)\b",
        approved_terms=("ensifentrine", "ohtuvayre", "rpl554"),
        burden_measure="COPD",
    ),
    "hfpef": ConditionProfile(
        scope=ConditionScope(
            conditionId="hfpef", condition="Heart failure with preserved ejection fraction (HFpEF)",
            registryPolicyVersion="adult-treatment-1", evidencePackVersion="aha-2022-fda-1",
        ),
        aliases=("hfpef", "heart failure with preserved ejection fraction", "preserved ejection fraction heart failure"),
        registry_query='"heart failure with preserved ejection fraction" OR HFpEF',
        registry_pattern=r"\b(?:HFpEF|heart failure with preserved (?:left ventricular )?ejection fraction)\b",
        approved_terms=("finerenone", "kerendia"),
    ),
    "hfref": ConditionProfile(
        scope=ConditionScope(
            conditionId="hfref", condition="Heart failure with reduced ejection fraction (HFrEF)",
            registryPolicyVersion="adult-treatment-1",
        ),
        aliases=("hfref", "heart failure with reduced ejection fraction", "reduced ejection fraction heart failure"),
        registry_query='"heart failure with reduced ejection fraction" OR HFrEF',
        registry_pattern=r"\b(?:HFrEF|heart failure with reduced (?:left ventricular )?ejection fraction)\b",
    ),
    "ipf": ConditionProfile(
        scope=ConditionScope(
            conditionId="ipf", condition="Idiopathic pulmonary fibrosis",
            registryPolicyVersion="adult-treatment-1",
        ),
        aliases=("ipf", "idiopathic pulmonary fibrosis"),
        registry_query="Idiopathic Pulmonary Fibrosis",
        registry_pattern=r"\b(?:IPF|idiopathic pulmonary fibrosis)\b",
    ),
    "type-2-diabetes": treatment_profile(
        "type-2-diabetes", "Type 2 diabetes",
        r"\b(?:type[ -]?(?:2|II) diabet(?:es|ic)|T2D(?:M)?)\b",
        ("t2d", "t2dm", "type ii diabetes", "type 2 diabetes mellitus"),
        pack="ada-2026-fda-1", approved=("empagliflozin", "jardiance"),
    ),
    "ckd": treatment_profile(
        "ckd", "Chronic kidney disease", r"\b(?:CKD|chronic kidney disease)\b",
        ("ckd", "chronic renal disease"), pack="kdigo-2024-fda-1",
        approved=("empagliflozin", "jardiance"),
    ),
    "type-1-diabetes": treatment_profile(
        "type-1-diabetes", "Type 1 diabetes",
        r"\b(?:type[ -]?(?:1|I) diabet(?:es|ic)|T1D(?:M)?)\b",
        ("t1d", "t1dm", "type i diabetes", "type 1 diabetes mellitus"),
    ),
    "hypertension": treatment_profile(
        "hypertension", "Essential hypertension",
        r"\b(?:(?:essential|primary|resistant|uncontrolled|systemic) hypertension|high blood pressure)\b",
        ("hypertension", "high blood pressure", "primary hypertension"),
    ),
    "obesity": treatment_profile("obesity", "Obesity", r"\bobesity\b"),
    "atrial-fibrillation": treatment_profile(
        "atrial-fibrillation", "Atrial fibrillation", r"\b(?:atrial fibrillation|a[ -]?fib)\b", ("afib", "a-fib"),
    ),
    "rheumatoid-arthritis": treatment_profile(
        "rheumatoid-arthritis", "Rheumatoid arthritis", r"\brheumatoid arthritis\b", ("ra",),
    ),
    "multiple-sclerosis": treatment_profile(
        "multiple-sclerosis", "Multiple sclerosis", r"\bmultiple sclerosis\b", ("ms",),
    ),
    "migraine": treatment_profile("migraine", "Migraine", r"\bmigraines?\b", ("migraines",)),
    "parkinsons": treatment_profile(
        "parkinsons", "Parkinson disease", r"\bparkinson(?:['’]s)? disease\b", ("parkinson's disease", "parkinsons"),
    ),
    "major-depression": treatment_profile(
        "major-depression", "Major depressive disorder",
        r"\b(?:major depress(?:ive disorder|ion)|MDD)\b", ("mdd", "major depression"),
    ),
    "nsclc": treatment_profile(
        "nsclc", "Non-small cell lung cancer",
        r"\b(?:non[ -]?small[ -]cell lung (?:cancer|carcinoma)|NSCLC)\b", ("nsclc", "non small cell lung cancer"),
    ),
}

AMBIGUOUS = {
    "heart failure": ("hfpef", "hfref"),
    "hf": ("hfpef", "hfref"),
    "pulmonary fibrosis": ("ipf",),
    "diabetes": ("type-2-diabetes", "type-1-diabetes"),
    "diabetes mellitus": ("type-2-diabetes", "type-1-diabetes"),
    "lung cancer": ("nsclc",),
}


def hosted_scope() -> ConditionScope | None:
    """The authenticated public demo only serves the reviewed asthma scope."""
    return ASTHMA_SCOPE if os.getenv("BRIEFING_API_TOKEN") else None


def resolve_condition(text: str) -> tuple[bool, list[ConditionProfile]]:
    normalized = " ".join(text.casefold().replace("’", "'").split())
    if normalized in AMBIGUOUS:
        return False, [PROFILES[condition_id] for condition_id in AMBIGUOUS[normalized]]
    exact = [profile for profile in PROFILES.values()
             if normalized in profile.aliases or normalized == profile.scope.condition.casefold()]
    if exact:
        return True, exact
    if not normalized:
        return False, sorted(PROFILES.values(), key=lambda profile: (
            profile.scope.evidencePackVersion is None, profile.scope.condition.casefold(),
        ))
    return False, [
        profile for profile in PROFILES.values()
        if len(normalized) >= 3 and any(alias.startswith(normalized) for alias in profile.aliases)
    ]
