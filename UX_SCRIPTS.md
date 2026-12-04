---
product_definition_contract: prd-ux-scripts:v1
document: ux-scripts
definition_id: adult-asthma-briefing-demo
revision: 1
implementation_status: ready
supersedes: none
prd_sha256: aae6c129cc2879b42180d9424fff4927e125a65250064b1333f32e29452c2507
---

# Adult asthma demo UX scripts

## 1. Priority Definitions and Persona Keys

P0 is required for the demo. P1 is next, P2 is later, and P3 is optional. This demo defines P0 only. **Strategy-Analyst** generates and refines the brief. **Clinical-Reviewer** verifies claims in the same view.

## 2. Stories

[User stories and acceptance criteria](USER_STORIES.md) are the source of record for the IDs below.

## 3. UX Scripts

### FLOW-1 — Generate the brief

- **Trace:** US-1.1, PRD §6, PRD §7, PRD §9
- **State:** Ready

#### SCREEN 1 — Condition entry

- The analyst sees “Condition briefing” and “Condition,” enters “Asthma,” and selects [Generate brief].
- Acknowledge the request immediately with a dedicated loading view showing the briefing scope. Highlight the current worker-reported milestone as it becomes available. Keep the indicator indeterminate and explain longer waits. If the connection is interrupted, restore the inputs and focus [Check briefing status] to reconnect to the same run. If the run fails, focus [Try again] to start a new run with the same inputs.

#### SCREEN 2 — Adult asthma brief

- Show “Adult asthma,” “U.S. care and approvals,” and “Briefing date {date}.”
- Show one takeaway per section under “At a glance.” If supported, show “What to watch” with its citation.
- Use the headings “Current care,” “Treatments in development,” and “Organizations involved.” Near the pipeline, show “Trial search includes international studies.” Display the shortlist and link organization roles to their study records.
- [View research activity] opens the tool name, validated search arguments, result summary, and linked records. Label the evidence “Live search” or “Saved records.” Use “Recorded replay” when displaying a recorded model trace.

### FLOW-2 — Verify a care claim

- **Trace:** US-2.1, PRD §7, PRD §10
- **State:** Ready

#### SCREEN 3 — Evidence detail

- The reviewer selects [View guideline evidence] beside a care claim. The app displays “Guideline evidence,” the publisher, section, applicable population, supporting text, “Source date {date},” and “Retrieved {timestamp}.”
- [Open guideline section] opens the original source. [Close evidence] returns focus to the citation. Trial and FDA citations open the equivalent record details with [Open study record] or [Open FDA evidence].

### FLOW-3 — Refine the pipeline

- **Trace:** US-3.1, PRD §7, PRD §12
- **State:** Ready

#### SCREEN 4 — Follow-up and filtered brief

- In “Ask a follow-up,” the analyst enters “Show only phase 3 trials” and selects [Send].
- The app keeps the adult asthma scope and shows “Phase 3” and “Matching studies {count}.” Organization roles reflect the displayed studies.
- [Clear phase filter] restores the original pipeline. [Start new briefing] returns to condition entry with no prior scope or filter.

### FLOW-4 — Handle evidence gaps and personal requests

- **Trace:** US-4.1, US-5.1, PRD §7, PRD §9, PRD §16
- **State:** Ready

#### SCREEN 5 — Coverage and recovery

- An unmatched condition offers [Browse supported conditions] with a coverage label for each choice. Conditions with trial-only coverage can still generate a study and organization briefing.
- Missing reviewed care summaries show a guideline coverage gap. Live source evidence lists MedlinePlus, PubMed, and openFDA references, including empty results and failed calls. Research activity shows per-provider API outcomes.
- A completed trial search with zero eligible matches shows “No matching trials.” Offer [Clear phase filter] when a filter is active. If a phase search fails and the other returns studies, show “Trial results are incomplete,” identify the failed phase, and keep the returned studies and documented organization roles visible.
- When a phase search fails and there are no usable live studies, show “Live trial evidence is unavailable.” Keep other supported sections readable and offer [Refresh briefing]. If verified saved records are available, also show “Showing saved records from {date}.”
- For a county without a published estimate, show “No county estimate published.” When the CDC request fails, show “County estimate unavailable.” Research activity lists the outcome of each call, including model selection and registry processing metadata.

#### SCREEN 6 — Personal treatment redirect

- A synthetic personal dosing request triggers “For an individual dose or treatment decision, speak with a clinician. You can still review care for adults with asthma as a population.”
- [View adult asthma overview] starts the population-level workflow.

## 4. Edge Cases

- Mark missing fields “Unknown.” Show material conflicts or coverage gaps beside the affected claim or section.
- After a fresh session, a follow-up without a condition shows “Enter a condition to start a briefing.”
- When a retry succeeds, replace the outage and saved-record messages with the live result and keep the current scope.

## 5. Summary, P0 Scope, and Next Steps

Ready for implementation — US-1.1, US-2.1, US-3.1, US-4.1, US-5.1. Confirm guideline sources before publishing reviewed summaries. Rehearse condition entry, citation review, and the Phase 3 follow-up, then show the guardrail and eval pass/fail results.
