"""Local condition terminology and approved registry queries for adult briefs."""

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
}

AMBIGUOUS = {
    "heart failure": ("hfpef", "hfref"),
    "hf": ("hfpef", "hfref"),
    "pulmonary fibrosis": ("ipf",),
}


def resolve_condition(text: str) -> tuple[bool, list[ConditionProfile]]:
    normalized = " ".join(text.casefold().split())
    if normalized in AMBIGUOUS:
        return False, [PROFILES[condition_id] for condition_id in AMBIGUOUS[normalized]]
    exact = [profile for profile in PROFILES.values()
             if normalized in profile.aliases or normalized == profile.scope.condition.casefold()]
    if exact:
        return True, exact
    if not normalized:
        return False, list(PROFILES.values())
    return False, [
        profile for profile in PROFILES.values()
        if len(normalized) >= 3 and any(alias.startswith(normalized) for alias in profile.aliases)
    ]
