# Condition briefing for health system strategy

## User and decision

A health system strategy analyst enters a condition before a service-line or innovation planning discussion. The briefing helps them understand how care is delivered today, what developments warrant monitoring, and which organizations are involved. The analyst can open the evidence behind each substantive claim before sharing the briefing.

## Briefing contract

Show the normalized condition, population, geography for care and approval claims, and briefing date. Show the scope of the trial search separately when it includes multinational studies.

| Section | Contents and evidence |
| --- | --- |
| Standard of care | Population-level care pathways and their scope, tied to dated guidance and linked sections or pages. Use an official regulator source for approval claims specific to the indication and jurisdiction. |
| Treatments in development | Selected relevant interventions with trial phase, registry status, record update date, and linked NCT ID. Preserve unknown fields. A registry status describes the study and provides no efficacy or approval determination. |
| Companies and institutions | Organizations tied to named evidence and explicit roles such as lead sponsor or collaborator. Deduplicate displayed organizations while preserving their roles across studies. A trial role alone establishes neither ownership nor market leadership. |

Use public evidence with source IDs, source dates and retrieval timestamps. Validate citations against the evidence available to that run. Explain material gaps where they appear, including sparse coverage, conflicting guidance, or unavailable sources. Show the age of saved evidence and distinguish a successful empty search from a failed provider request. Keep the briefing for organizational planning. For requests for individual diagnosis, dosing, or treatment selection, offer an evidence-based population overview and direct the person to a clinician for individual decisions.

## Condition lookup and evidence packs

Accept named conditions beyond the example catalog. Preserve known aliases and start research directly when a condition resolves to one choice. When a term has several plausible scopes, offer those choices and a broad search when the supplied name is specific enough to search. Keep the existing adult population, U.S. care and approvals, and international trial scope. Adult asthma remains the interview example. Use a short follow-up such as “Show only phase 3 trials” to demonstrate reuse of the condition and scope within the session.

Generate a dated source pack on every live run. Call the MedlinePlus, PubMed, and openFDA APIs directly for matching health topics, guidelines and systematic reviews, and drug label references. Show which providers returned evidence, were empty, or were unavailable. Link the original records and show available source dates and retrieval time. Use these sources for discovery and attributed context. Clinical recommendations and verified approval claims require evidence reviewed for the applicable population, indication, and jurisdiction.

Start source selection with these authorities. Confirm the edition, applicable population, and reuse terms before ingestion. Use permitted excerpts or authored summaries with precise citations where redistribution is restricted.

- U.S. guideline context from [NHLBI’s focused asthma guideline updates](https://www.nhlbi.nih.gov/health-topics/asthma-management-guidelines-2020-updates) and complementary international context from the [GINA report directory](https://ginasthma.org/reports/). Preserve the source and scope of each recommendation.
- Study records and organization roles from the [ClinicalTrials.gov API](https://clinicaltrials.gov/data-api/api) and its [study record field documentation](https://clinicaltrials.gov/data-api/how-download-study-records).
- U.S. indication and approval verification through [Drugs@FDA](https://www.fda.gov/drugs/drug-approvals-and-databases/about-drugsfda).
