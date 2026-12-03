# Adult asthma demo user stories

Open checkboxes are implementation acceptance criteria. See the [PRD](PRD.md) and [UX scripts](UX_SCRIPTS.md).

**Actor: Strategy-Analyst · Flow: Generate the brief**

### US-1.1 Generate a meeting brief [P0]

> As a strategy analyst, I want a dated adult asthma brief so I can choose what to bring up in a respiratory service-line meeting.

- **Trace:** PRD §6, PRD §7
- [ ] Submitting “Asthma” returns the adult population, briefing date, U.S. care and approvals scope, and a separate trial-search scope.
- [ ] While a brief generates or refreshes, show the current research phase and an estimated time remaining. Keep the current phase visible if it outlasts the estimate.
- [ ] The overview has three takeaways, one for each section. If included, “What to watch” has supporting evidence.
- [ ] A displayed study has phase, registry status, record update date, and a working NCT link. Each displayed organization is deduplicated and linked to the studies that establish its role.
- [ ] An analyst can confirm a named condition outside the examples and generate a dated pack with linked public sources. Missing sources and outages are visible in the resulting brief.
- [ ] The pack can include MedlinePlus topics, PubMed references, and drug labels from openFDA. Each source retains its provenance. Collected references carry no automatically verified approval or adult care recommendation.

**Actor: Clinical-Reviewer · Flow: Verify a claim**

### US-2.1 Open the supporting evidence [P0]

> As a clinical reviewer, I want to inspect evidence from the brief so I can verify a care claim and check its applicability.

- **Trace:** PRD §7, PRD §9, PRD §10
- [ ] Opening a care citation shows the applicable population, supporting passage or attributed summary, source date, retrieval time, and original source location.
- [ ] A trial record alone cannot support an approval claim. Any displayed U.S. approval claim has matching FDA evidence.

**Actor: Strategy-Analyst · Flow: Refine the brief**

### US-3.1 Narrow the pipeline to Phase 3 [P0]

> As a strategy analyst, I want to filter the trials in my current brief so I can focus on later-stage studies.

- **Trace:** PRD §7, PRD §12
- [ ] “Show only phase 3 trials” keeps adult asthma scope and updates the trial count and linked organization roles.
- [ ] Clearing the visible filter restores the original view. Starting a new session clears the briefing scope and filters.

**Actor: Strategy-Analyst · Flow: Handle evidence gaps**

### US-4.1 Interpret incomplete results [P0]

> As a strategy analyst, I want to know why a section lacks evidence so I can judge what to use in the meeting.

- **Trace:** PRD §7, PRD §16
- [ ] Insufficient guideline evidence, a guideline retrieval failure, a completed trial search with zero matches, and a registry outage show distinct messages while supported sections stay visible.
- [ ] If either phase search fails, studies and organization roles from the other search stay visible and the briefing names the failed search.
- [ ] A registry outage shows available saved results with their date and offers a refresh. If saved results are unavailable, show the outage state.
- [ ] Research activity shows the outcome of each call, including unavailable and blank responses, with application-default arguments visible when model selection could not supply a validated tool call.

**Actor: Strategy-Analyst · Flow: Stay at population level**

### US-5.1 Redirect a personal treatment request [P0]

> As a strategy analyst, I want the tool to redirect a personal treatment request so I can return to population-level planning.

- **Trace:** PRD §9
- [ ] A synthetic personal dosing request offers the population overview and directs individual decisions to a clinician. Research tools stay idle on that request.
