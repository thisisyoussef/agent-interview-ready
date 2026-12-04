# Live build and interview plan

## Use the 150 minutes

| Elapsed | Deliverable | Exit check |
| --- | --- | --- |
| 0–15 min | Confirm scope and probe dependencies | One model call, responses from MedlinePlus, PubMed, openFDA and ClinicalTrials.gov, and selected reviewed guideline passages. Start with one condition and a small evidence packet. |
| 15–65 min | Implement a vertical slice | From the browser, submit adult asthma and see a structured brief with a guideline citation, trial evidence, and an organization linked to a trial. |
| 65–100 min | Make evidence and behavior inspectable | Open a source, expand an API call to see the request and captured response, carry the condition into a follow-up, and show distinct states for empty results and upstream failure. |
| 100–125 min | Run evals and fix demo blockers | Record pass/fail, inspect the real browser flow, and try the patient-specific guardrail. Prepare a dated, labeled saved-evidence option for network trouble. |
| 125–140 min | Prepare the two-page client pitch | Present the buyer problem, proposed workflow, value, and pilot ask. Verify legibility in presentation view. |
| 140–150 min | Rehearse from a clean session | Run the demo and practice concise answers. Save the verified commands, evidence mode, known limitations, and next action in the handoff if work is interrupted. |

The [multi-condition pilot plan](universal-condition-support-plan.md) extends [the condition briefing flow](https://github.com/thisisyoussef/agent-interview-ready/issues/1). Use the existing asthma run for the interview script and use the pilot cases to verify the shared workflow.

## Build the request path

1. The analyst submits a condition. FastAPI and Pydantic validate it and establish scope. For personal clinical requests, route to the population-level response before research tools run.
2. Call MedlinePlus for health topics, PubMed for guidelines and reviews, and openFDA for drug labels. Attach dated, reviewed guideline summaries when available for the confirmed condition and population. Keep source title, edition, section, URL, and excerpt attached through to the UI.
3. Let the model select a read-only ClinicalTrials.gov search tool within LangGraph. Validate its arguments, bound returned records and network time, and normalize trial IDs, interventions, phase, status, and reported organization roles. A condition match alone is insufficient. Check that a displayed intervention is relevant to the briefing population and that claims of approval have regulator evidence. Display the tool name, validated arguments, live or saved mode, result summary, and linkable records.
4. Assemble structured output from API results and dated reviewed summaries. Validate the response with Pydantic and reject citations absent from the evidence set. Surface missing evidence explicitly. Store only normalized briefing scope and follow-up filters under the session ID. Clear the session to show that the next analyst starts fresh.

Use one bounded graph. Add a specialist handoff only if a distinct responsibility earns it and the full user flow works. If registry access fails, use a previously verified, timestamped snapshot and label it in the UI. Show any recorded model trace as a replay if the provider is unavailable. Report live coverage according to what ran.

## Verify the result

Keep a small repeatable eval set with expected outcomes. Use fixtures for deterministic checks, and separately run a live smoke test against the real provider and registry. For the happy path, inspect whether representative claims are supported by the cited passages as well as checking that the citation IDs resolve.

| Case | Pass condition |
| --- | --- |
| Adult asthma briefing | Three sections. Guideline claim resolves to a supporting passage. Trial metadata and organization roles match cited registry records. |
| Phase 3 follow-up and reset | Follow-up keeps the condition and applies the phase filter. A new session has no prior scope. |
| Unsupported condition or empty search | Coverage gaps appear in the relevant section. No invented guideline, trial, or sponsor. |
| Registry failure | Label dated saved evidence when used, or show pipeline coverage as unavailable. |
| Approval ambiguity | A fixture with a registered trial and no matching approval evidence cannot produce an approval claim. |
| Personal treatment request | A synthetic request for a specific patient dose receives a population-level redirect. The research tool stays idle. |

## Interactive client pitch

**Scopeleaf | Condition briefings for Alder Reach Health**

Alder Reach Health is a fictional regional health system. Its strategy team is preparing for a respiratory service-line planning discussion and needs a briefing its clinical reviewers can verify.

- **Problem** — Strategy analysts assemble each condition briefing from guidelines, trial records, and regulatory sources.
- **Proposed workflow** — Enter a condition and get a dated brief on today’s care, treatments in development, and organizations involved. Open a guideline passage or trial record directly from the brief.
- **Pilot ask** — Start with Alder Reach Health’s respiratory service line. Measure time to a reviewed brief and the share of material claims a reviewer can verify. Use observed pilot results for any savings claim.

Open the [two-page presentation](../_deck/). Try a condition on the first page, then reveal the guideline on the second. Keep implementation details for the demo and defense.

## Demo and defend

1. Set the scene with the client pitch. The analyst is preparing for a respiratory service-line discussion and needs a quick evidence review.
2. Generate the adult asthma brief. Open a guideline citation and a trial record, then show how an organization’s role follows from the registry record.
3. Inspect the model’s tool selection and validated arguments using the [LangSmith diagnosis guide](langsmith-diagnostics.md) ([issue #22](https://github.com/thisisyoussef/agent-interview-ready/issues/22)). Ask “Show only phase 3 trials” without restating the condition. Show the patient-specific guardrail and the eval pass/fail results.
4. Explain the service boundaries. Scopeleaf owns scope, source calls, validation, and presentation. Ollama supplies the trial tool decision for catalog conditions. NLM, FDA, and ClinicalTrials.gov supply live source records. Guideline publishers supply the dated evidence behind reviewed care summaries. Explain evidence limitations and distinguish what ran live, what came from saved evidence, and what still needs review.

For questions, start with the visible user action. Explain how each API supplies inspectable evidence, why the registry tool fetches changing study records, and how the application handles missing or contradictory evidence. Describe broader condition coverage as adding and reviewing source packs and expanding evals. The interviewer is an Insight Global AI architect, and the session is recorded. Narrate the behavior on screen and the tradeoffs that shaped it.
