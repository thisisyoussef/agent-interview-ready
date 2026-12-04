# Universal condition briefing support

## Open lookup and live collection

Scopeleaf accepts named conditions beyond the example catalog in the local and hosted application paths. Curated aliases and subtype choices remain available. A confirmed new name uses a bounded search for interventional treatment trials with adult eligibility. Each live run creates a dated pack from MedlinePlus, PubMed, and openFDA. Packs retain original links, available source dates, retrieval times, and an independent outcome for each source.

The API recomputes the condition selected by the analyst before enqueuing a run. The worker can restore that scope and its pack after a lease reclaim. Trial fallback remains keyed by condition, population, jurisdiction, geography, and registry policy. Published care recommendations and verified U.S. approvals still use reviewed evidence. Automatically collected topics, indexed literature, and drug labels are available for inspection. The clinical sign-off gate for displaying the local pilot claims publicly still applies.

The original pilot and delivery plan below records how the example catalog and reviewed evidence were introduced. The [runtime documentation](../README.md#runtime-boundaries) describes the current implementation.

## Pilot delivery

The local catalog supports 17 adult conditions. Asthma, COPD, HFpEF, type 2 diabetes, and chronic kidney disease have source-linked guideline and FDA evidence. The other 12 conditions have registry and organization evidence with explicit care and FDA coverage gaps. The clinical summaries for COPD, HFpEF, type 2 diabetes, and CKD are visible in the local app with a pending review label. Independent clinical sign-off remains a release gate for wider use. [VA/DoD COPD guideline](https://www.healthquality.va.gov/HEALTHQUALITY/guidelines/CD/copd/COPD-CPG_2026-CPG_final_20261007.pdf#page=39) · [AHA/ACC/HFSA guideline](https://professional.heart.org/en/-/media/832EA0F4E73948848612F228F7FA2D35.pdf#page=111) · [ADA 2026 standards](https://diabetesjournals.org/care/article/49/Supplement_1/S183/163934) · [KDIGO CKD guideline](https://kdigo.org/wp-content/uploads/2024/03/KDIGO-2024-CKD-Guideline.pdf#page=103)

## Product decision

Accept a broad range of named conditions through one input and report the available evidence for each section. A strategy analyst can investigate any condition the app can resolve. A clinical reviewer can see which sections are supported, what population the evidence covers, and where the brief stops.

Proposed first boundary is population-level planning for adults, with U.S. care and approvals and a separately labeled international trial search. Pediatric scope, additional care jurisdictions, and indication matching for device authorizations would get their own source policies. Individual treatment requests continue through the existing local redirect.

## What the analyst sees

1. **Enter a condition.** Match reviewed aliases first. Offer named choices for ambiguous terms such as “heart failure.” Ask for a clarification when the app cannot distinguish a condition from a symptom, abbreviation, or broad disease family. Keep patient details out of queries and logs.
2. **Check coverage.** For a confirmed match, show the normalized condition, population, jurisdictions, and known review coverage. If care or approvals have no reviewed source for that scope, the analyst can still open a registry-only brief.
3. **Review a single brief.** Keep Current care, Treatments in development, and Organizations involved in the existing layout. Cite claims individually. Show source date and retrieval time after opening a citation. Preserve the existing Phase 3 follow-up and recompute organization roles from the filtered shortlist.

| Result | What to show |
| --- | --- |
| Reviewed evidence available | Show findings only within the reviewed population and jurisdiction, with source links. |
| No reviewed source for a section | Say “No reviewed guideline for this scope” or “Approval not verified for this indication.” Keep other sections usable. |
| Successful trial search with zero eligible studies | Say “No eligible studies found in this search” and show its scope. For a local filter, say “No studies match the current filters.” |
| Provider unavailable | Name the affected provider or section. Offer the last eligible saved result with its original date, or show the unavailable state and retry action. |
| Ambiguous or unresolved input | Ask the analyst to confirm a condition or refine the term before submitting a run. |

## API and ownership

Use a hybrid of reviewed condition packs and bounded registry search. A pack-only catalog is straightforward to audit and limits how many conditions can run. An open retrieval workflow expands discovery and makes each output harder to verify. The hybrid supports registry discovery at launch and lets clinical evidence coverage grow through explicit review.

1. **Condition resolution and catalog.** FastAPI owns canonical condition IDs and supported scopes. A proposed `GET /conditions?q=…` returns labeled candidates with coverage hints. Import a licensed, versioned terminology dataset locally so text typed by the analyst stays within the app. Use aliases for matching and external terminology codes for reference. A terminology match establishes identity for search, while the reviewed pack establishes evidence coverage. [NLM Clinical Table Search Service](https://clinicaltables.nlm.nih.gov/about.html)
2. **Run request.** The Next.js UI submits the confirmed `conditionId`, population, care and approval jurisdiction, trial geography, and optional county FIPS to `POST /runs`. Keep `GET /runs/{id}` for polling and the named response sections. During migration, accept the existing asthma aliases and preserve old asthma runs. Stamp resolved scope, search policy version, and evidence pack versions onto each job. The frontend reads the returned scope for titles, filters, and recovery messages.
3. **Evidence policy.** A reviewed pack records aliases, population boundaries, evidence versions, permitted summaries, source dates and links, optional indication-level FDA evidence, and optional approved burden measures. The worker attaches reviewed summaries by exact condition, population, jurisdiction, and pack version. Each live briefing calls MedlinePlus, PubMed, openFDA, and ClinicalTrials.gov. Missing pack coverage stays explicit. Keep reviewed care and approvals separate from trial evidence. Add a new care pack through publication and review of its data files, without a new workflow branch. [Drugs@FDA](https://www.fda.gov/drugs/drug-approvals-and-databases/about-drugsfda)
4. **Registry and organizations.** LangGraph passes validated condition and population criteria into the bounded ClinicalTrials.gov adapter. Replace asthma title rules and the fixed drug-only shortlist with scope-aware relevance rules. Check condition, subtype, age, intervention purpose, and study eligibility before labeling a match. Keep phase-free interventions distinguishable, retain unknown fields, and link organization roles to the records that establish them. Use a separate dated FDA source to verify an exact product, use, population, and jurisdiction. [ClinicalTrials.gov API](https://clinicaltrials.gov/data-api/api)
5. **Storage, retry, and freshness.** SQLite stores the normalized run scope and source provenance. The existing last-live fallback is global because it only serves asthma today. Before adding a second condition, key retries, saved results, and checkpoints by condition, population, trial geography, and search-policy version. Keep original retrieval timestamps. Resume against the same scope and versions, or ask for an explicit refresh. Enable CDC burden only when a reviewed condition-to-measure mapping exists and the analyst requests a supported geography. [CDC PLACES measures](https://www.cdc.gov/places/measure-definitions/index.html)

## Delivery sequence and release gates

| Stage | Deliverable | Exit check |
| --- | --- | --- |
| **1. Scope and migration** | Extract asthma into the first versioned pack. Add condition resolution, scoped job fields, and scope-safe fallback. | Fresh and existing asthma briefs still render. A simulated COPD outage cannot load an asthma snapshot. A retry retains the original scope after a worker restart. |
| **2. Two reviewed conditions** | Pilot adult COPD and heart failure with preserved ejection fraction (HFpEF). COPD validates a related disease in the same clinical area. HFpEF tests subtype disambiguation and a different source family. Confirm current editions, scope, and reuse terms before ingesting. | Clinical review signs off on a fixed set of care and approval claims per condition. A generic “heart failure” input prompts for scope, and trial shortlists pass relevance checks for each confirmed subtype. |
| **3. Registry-first breadth** | Enable clearly labeled partial briefs for resolved conditions outside reviewed packs. Test sparse and rare conditions as well as interventions with no drug phase. | An unpacked condition can return cited trials and organizations. Unavailable care, unverified approval, no trial matches, registry outage, and dated fallback are visually and structurally distinct. |
| **4. Repeatable coverage expansion** | Give evidence owners an ingestion, review, publication, and retirement process. Track coverage, stale sources, relevance, validation failures, and service latency by condition. | A maintainer can add a reviewed condition pack and pass the same acceptance suite. Test one strategy reader’s scan and one clinical reviewer’s citation check before widening coverage. |

Start the first two packs by scoping sources with a clinical reviewer. GOLD and the AHA/ACC/HFSA guideline are candidate references. Verify their applicability to the proposed U.S. adult brief and source reuse before ingestion. [GOLD COPD reports](https://goldcopd.org/2026-gold-report-and-pocket-guide/) · [AHA heart-failure clinical update](https://professional.heart.org/-/media/Files/Professional/Quality-Improvement/Get-With-the-Guidelines-HF/HF-Awareness-Week-2023/2023New-Heart-Failure-Guidelines-Impact-on-the-Patient-Journey-The-Healthcare-Professional-Perspecti.pdf)

Run the release gates at the FastAPI/worker boundary with fixed provider cases, then run a live provider smoke test and browser walkthrough. Treat any cross-condition evidence leak, unresolved citation, unsupported indication claim, or personal-treatment request sent to a research provider as a blocking defect.


## Add or revise coverage

1. Add or revise a profile in [the local condition catalog](../briefing/conditions.py), including explicit aliases, registry terms, exclusions, and any verified county measure. Increment the registry policy version when changing shortlist eligibility.
2. For guideline and FDA coverage, add source-linked authored summaries in [the evidence pack](../briefing/pilot_evidence.py). Record the population, publication and review dates, jurisdiction where applicable, and exact source location. Increment the evidence pack version when its contents change. A queued run whose pinned version is no longer installed requires a fresh request.
3. Run the worker ingestion command, then check the offline regression suite and a live browser run. For regular expansion, confirm a clinical reviewer can trace each representative claim and an analyst can explain what a missing or unavailable section means.

## Verification record

- Offline coverage exercises legacy SQLite migration and asthma response decoding, condition resolution, cross-condition and cross-policy fallback isolation, checkpoint scope, registry-only behavior, and HFpEF trial matching.
- Browser runs verified COPD (8 studies and the COPD CDC measure), HFpEF (7 studies, 2 with Phase 3), adult asthma (6 studies and the asthma CDC measure), and registry-only IPF (8 studies and explicit care and FDA coverage gaps). Study counts describe the retrieved shortlist on December 3, 2026.
