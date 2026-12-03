# Condition briefing exemplars and UI directions

Reviewed December 3, 2026.

A health system strategy analyst enters a condition, reads a scoped briefing before a service-line meeting, and opens the evidence behind the claims they plan to share. The briefing covers standard of care, treatments in development, and the companies and institutions involved.

## Existing products

| Exemplar | What public material shows | Pattern to borrow |
| --- | --- | --- |
| Gosset | Advertises generated indication landscapes, standard-of-care reports backed by guidelines and drug labels, and linked drug, trial, and company data. The public TL1A example frames the development landscape around a mechanism and named company programs. | Connect each intervention to its study evidence and the organizations behind it. |
| Norstella Atlas CI | Documents an indication-to-deliverable workflow with sourced competitive landscapes, drug profiles, catalyst timelines, and executive briefings. Its asset profiles bring together phase, status, and company. | Return a briefing with a predictable structure from a short request. |
| Clarivate Disease Landscape & Forecast | Its public G7 asthma report description covers current and emerging therapies, associated companies, and where emerging options could fit in the treatment algorithm. The product is marketed for commercial forecasting. | Put geography and population in the heading and organize findings around care context. |
| Citeline Patient Intelligence and Pharmaprojects+ | Citeline describes a standard-of-care view beginning in oncology, organized by biomarker, therapy line, and region, alongside its broader ecosystem of drug, trial, and site intelligence. Pharmaprojects+ exposes filters for disease, mechanism, company, and development stage. | Make population details and phase visible filters when the underlying evidence supports them. |
| OpenEvidence and ClinicalTrials.gov | OpenEvidence documents cited clinical answers. ClinicalTrials.gov exposes study details, results when available, and record history, with an NCT ID, study sponsor, and record update date. | Let the reader move directly from a summary claim to the passage or record that supports it. |

Sources for generated briefings and disease reports. [Gosset](https://gosset.ai/), [public Gosset TL1A example](https://gosset.ai/lens/tl1a/), [Norstella Atlas CI](https://www.evaluate.com/solutions/norstella-atlas/norstella-atlas-ci/), [Clarivate asthma report](https://clarivate.com/life-sciences-healthcare/report/dlsfim0001-2024-biopharma-asthma-disease-landscape-forecast-g7-2024/).

Sources for filters and evidence review. [Citeline Patient Intelligence](https://citeline.com/resources/citeline-launches-patient-intelligence/), [Pharmaprojects+](https://citeline.com/products-services/pharmaprojects/), [OpenEvidence Ask guide](https://www.openevidence.foundation/user-guide/ask-overview), [ClinicalTrials.gov study-record guide](https://clinicaltrials.gov/study-basics/how-to-read-study-record).

The comparison uses public product documentation and examples. Logged-in workflows, output accuracy, and whether one request reliably produces all three required sections for adult asthma remain unverified. The product opportunity is a hypothesis about fit for service-line planning.

## Five UI directions

1. **Meeting brief. Start from what the analyst needs to explain.** After condition entry, show the normalized condition, population, care and approval geography, and briefing date. Use three anchored sections for standard of care, treatments in development, and companies and institutions. Show trial-search geography in the pipeline section. This is the fastest route to a first read and needs drill-down for deeper review.
2. **Evidence review. Keep the claim beside its support.** Open citations in a side panel with the supporting guideline excerpt or relevant trial fields, publisher, date, and original record link. Put coverage gaps where claims would appear. Give a successful empty search, unavailable source, and dated saved evidence distinct labels. This layout earns its space when reviewers challenge individual claims.
3. **Pipeline explorer. Make comparisons consistent.** Use a compact table with intervention, phase, registry status, last update, and linked NCT ID. Keep phase and status filters visible and preserve unknowns. Show results and jurisdiction-specific approval evidence in their own fields when available. This suits repeated trial comparisons and makes a dense first screen if used as the landing view.
4. **Organization directory. Explain why each name is present.** Display each company or institution once, with its evidenced role and linked studies. Preserve sponsor and collaborator roles per study. This works well for stakeholder research and depends on accurate organization matching across records.
5. **Conversational refinement. Make follow-ups visible on the brief.** Let the analyst ask “Show only phase 3 trials.” Apply a visible, removable phase filter and preserve the displayed condition and scope. Use this when analysts want fast follow-ups and keep the active filter on screen so a reader can interpret what they see.

## Interview MVP

Lead with the meeting brief for adult asthma. Use a citation panel, a compact pipeline table, and organization rows that link back to trial records. Support one follow-up that changes a visible phase filter. In the demo, open a guideline citation, follow an organization role to the trial record, and apply and clear the phase filter. For a pilot, measure time from condition entry to a reviewed brief and the share of sampled material claims a reviewer can verify from the cited source.
