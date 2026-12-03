"""Condition resolution and scope-specific registry queries for adult briefs."""

import os
import re
from dataclasses import dataclass, replace
from hashlib import sha256
from unicodedata import normalize

from briefing.contracts import ASTHMA_SCOPE, LOOKUP_POLICY, ConditionScope

LOOKUP_PREFIX = "lookup-"
PERSONAL_TEXT = re.compile(
    r"^(?:i|i am) |\b(?:i'm|i've|my|me|we|our|you|your|patient|patients|"
    r"diagnos\w*|prescri\w*|dos(?:e|es|age|ing)|puffs?|"
    r"how|what|why|when|where|should|can i|could i|"
    r"date of birth|birth date|dob|mrn|medical record|ssn|phone number|\d+\s*(?:mg|mcg))\b"
    r"|\b\d{1,4}[-/]\d{1,2}[-/]\d{2,4}\b",
    re.I,
)


def condition_words(text: str) -> str:
    text = re.sub(r"['’]s\b", "", normalize("NFKC", text).casefold())
    return " ".join(re.findall(r"[^\W_]+", text))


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

    @property
    def is_lookup(self) -> bool:
        return self.scope.registryPolicyVersion == LOOKUP_POLICY

    def matches_study(self, title: str, conditions: list[str]) -> bool:
        if self.is_lookup:
            term = condition_words(self.scope.condition)
            labels = [condition_words(label) for label in conditions]
            # A single, matching condition label can support a title that uses
            # an acronym. Require corroboration in the title for mixed labels.
            return labels == [term] or (
                f" {term} " in f" {condition_words(title)} "
                and any(f" {term} " in f" {label} " for label in labels)
            )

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


def hosted() -> bool:
    return bool(os.getenv("BRIEFING_API_TOKEN"))


def scope_visible(scope: ConditionScope) -> bool:
    return not hosted() or scope == ASTHMA_SCOPE or scope.evidencePackVersion is None


def available_profile(profile: ConditionProfile) -> ConditionProfile:
    if scope_visible(profile.scope):
        return profile
    return replace(profile, scope=profile.scope.model_copy(update={"evidencePackVersion": None}))


def lookup_profile(text: str) -> ConditionProfile | None:
    label = " ".join(normalize("NFKC", text).replace("’", "'").split())
    words = condition_words(label)
    if (
        not 2 <= len(label) <= 180
        or not re.fullmatch(r"[^\W_](?:[^\W_]|[ ,·.()+’'/-])*", label)
        or any(char in text for char in "\n\r\t")
        or not any(char.isalpha() for char in words)
        or PERSONAL_TEXT.search(label)
    ):
        return None
    # Case and spacing variants share registry identity. Keep the supplied
    # capitalization for display, including gene symbols and abbreviations.
    key = sha256(label.casefold().encode()).hexdigest()[:48]
    return ConditionProfile(
        scope=ConditionScope(
            conditionId=f"{LOOKUP_PREFIX}{key}", condition=label, registryPolicyVersion=LOOKUP_POLICY,
        ),
        aliases=(),
        registry_query=f'"{label}"',
        registry_pattern="",
    )


def profile_for_scope(scope: ConditionScope) -> ConditionProfile | None:
    if scope.conditionId.startswith(LOOKUP_PREFIX):
        profile = lookup_profile(scope.condition)
    else:
        profile = PROFILES.get(scope.conditionId)
        if profile and scope.evidencePackVersion is None:
            profile = replace(profile, scope=profile.scope.model_copy(update={"evidencePackVersion": None}))
    return profile if profile and profile.scope == scope else None


def resolve_condition(text: str) -> tuple[bool, list[ConditionProfile]]:
    normalized = " ".join(normalize("NFKC", text).casefold().replace("’", "'").split())
    if normalized in AMBIGUOUS:
        suggestions = [PROFILES[condition_id] for condition_id in AMBIGUOUS[normalized]]
        if len(normalized) >= 5 and (lookup := lookup_profile(text)):
            suggestions.append(lookup)
        return False, suggestions
    exact = [profile for profile in PROFILES.values()
             if normalized in profile.aliases or normalized == profile.scope.condition.casefold()]
    if exact:
        return True, exact
    if not normalized:
        return False, sorted(PROFILES.values(), key=lambda profile: (
            profile.scope.evidencePackVersion is None, profile.scope.condition.casefold(),
        ))
    suggestions = [
        profile for profile in PROFILES.values()
        if len(normalized) >= 3 and any(alias.startswith(normalized) for alias in profile.aliases)
    ]
    lookup = lookup_profile(text)
    if lookup:
        suggestions.append(lookup)
    return False, suggestions
