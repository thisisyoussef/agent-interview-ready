# Adult asthma source integration

Endpoint probes ran December 3, 2026 from the workspace. This note follows the [source scouting and priorities](adult-asthma-data-sources.md).

## Endpoints and where they run

| Priority | Source and endpoint | Wiring |
| --- | --- | --- |
| P0 | **ClinicalTrials.gov (NIH/NLM)**. On `https://clinicaltrials.gov`, use `GET /api/v2/studies`, `GET /api/v2/studies/{nctId}`, and `GET /api/v2/version`. | The LangGraph tool runs a bounded server-side search. Normalize NCT ID, intervention, population, phase, status, sponsor and collaborator roles, and record update date. Use study lookup for fixture checks or explicit refresh. Keep the registry processing timestamp separate from our retrieval time. [API](https://clinicaltrials.gov/data-api/api) · [Field names](https://clinicaltrials.gov/data-about-studies/csv-download) · [Terms](https://clinicaltrials.gov/terms-conditions) |
| P0 | **NHLBI/NAEPP**. Published Clinician’s Guide PDF. | A separate command publishes a reviewed, versioned evidence pack to Qdrant. Keep the edition, exact page, source age band, and permitted passage or authored summary with each entry. The worker retrieves from the installed pack. [Clinician’s Guide](https://www.nhlbi.nih.gov/sites/default/files/publications/Asthma%20Clinicians%20Guide%20508_02-03-21.pdf#page=15) · [NHLBI reuse guidance](https://www.nhlbi.nih.gov/about/contact/trademark-branding-and-logo) |
| P0 | **FDA**. `GET https://api.fda.gov/drug/drugsfda.json`. | Match an application number for discovery and use FDA approval materials to verify the exact product, indication, and population. Seed one reviewed record for the demo so generation can run without a live FDA request. Direct accessdata PDF requests were blocked from this workspace. FDA’s public EXDENSUR approval summary was reachable. [openFDA](https://open.fda.gov/apis/drug/drugsfda/) · [FDA approval summary](https://www.fda.gov/drugs/drug-trials-snapshots/drug-trials-snapshots-exdensur) |
| P1 if burden is added | **CDC PLACES**. `GET https://data.cdc.gov/resource/swc5-untb.json`. | Pin the county dataset release. Cache a structured estimate by county FIPS (as text), measure, and estimate type. Preserve survey year, dataset release, confidence interval, units, and footnotes. Request on explicit geography or load on a schedule outside the generation path. [Dataset](https://data.cdc.gov/500-Cities-Places/PLACES-Local-Data-for-Better-Health-County-Data-20/swc5-untb/data) · [Measure definition](https://www.cdc.gov/places/measure-definitions/health-outcomes.html) · [Release notes](https://www.cdc.gov/places/current-release-notes/index.html) |
| P1 if burden is added | **CDC BRFSS**. `GET https://data.cdc.gov/resource/dttw-5yxu.json`. **CDC/NCHS NHIS**. Published national estimates. | For state current asthma, use BRFSS with `questionid=_CASTHM1`, state, survey year, `response=Yes`, and `break_out=Overall`. For national burden, use NHIS with its own year and source label. [BRFSS dataset](https://data.cdc.gov/Behavioral-Risk-Factors/Behavioral-Risk-Factor-Surveillance-System-BRFSS-P/dttw-5yxu) · [NHIS national figures](https://www.cdc.gov/nchs/fastats/asthma.htm) |
| P2 if publication findings are added | **PubMed (NIH/NLM)**. On `https://eutils.ncbi.nlm.nih.gov/entrez/eutils/`, use `esearch.fcgi` and `esummary.fcgi`. | Search by known NCT ID in the secondary-source field and retrieve candidate PMID metadata. Review the exact study, population, and endpoint. Check article-level reuse rights before taking full text. [NCBI APIs](https://www.ncbi.nlm.nih.gov/home/develop/api/) · [PMC reuse](https://pmc.ncbi.nlm.nih.gov/tools/oai/) |
| P2 if funding is added | **NIH RePORTER**. `POST https://api.reporter.nih.gov/v2/projects/search`. | An enrichment job can retrieve grant number, recipient organization, and fiscal year. Maintain grant-recipient and registry sponsor roles independently. [RePORTER API](https://api.reporter.nih.gov/) |
| P2 if regional utilization is added | **CDC Environmental Public Health Tracking**. Data Explorer and Tracking API. | Evaluate aggregate ED visits and hospitalization counts and rates. Confirm geography, age brackets, time range, coverage, and suppression by indicator. This scout verified the indicator descriptions. The API helper was unavailable via web research and a utilization query was not verified. [CDC Tracking asthma indicators](https://www.cdc.gov/environmental-health-tracking/php/data-research/asthma.html) |

## Verified request shapes and results

Use the HTTP client to encode these ClinicalTrials.gov Phase 3 parameters.

```text
GET https://clinicaltrials.gov/api/v2/studies
query.cond = Asthma
filter.advanced = AREA[StudyType]INTERVENTIONAL AND AREA[StdAge]ADULT AND AREA[Phase]PHASE3
filter.overallStatus = RECRUITING,ACTIVE_NOT_RECRUITING
sort = LastUpdatePostDate:desc
pageSize = 6
fields = NCTId,BriefTitle,Condition,Phase,OverallStatus,LastUpdatePostDate,LeadSponsorName,CollaboratorName,InterventionName,InterventionType,MinimumAge,StdAge,DesignPrimaryPurpose
```

The projected search returned 200. The selector is `DesignPrimaryPurpose` and the JSON path is `protocolSection.designModule.designInfo.primaryPurpose`. Before shortlisting, check actual age eligibility, primary indication, and intervention role. The adult search category includes mixed-age studies and can surface pediatric-focused matches. The status filter above was for the probe. A briefing that includes recently completed studies needs a broader status policy. [Record fields](https://clinicaltrials.gov/data-about-studies/csv-download)

| Probe | Observed |
| --- | --- |
| Registry version and detail | Version `2.0.5`, processing timestamp `2026-12-03T10:00:05`. NCT07359846 returned 200 and `hasResults=false`. [Study JSON](https://clinicaltrials.gov/api/v2/studies/NCT07359846) |
| CDC PLACES county query | With `locationid=26163&measureid=CASTHMA&datavaluetypeid=CrdPrv`, the Wayne County, Michigan query returned 2023 modeled crude adult prevalence of 12.3%, with 95% CI of 11.1–13.7%. Philadelphia County, FIPS 42101, returned an empty list. The release notes report missing 2023 BRFSS-based estimates for Pennsylvania and Kentucky. [County release notes](https://www.cdc.gov/places/current-release-notes/index.html) |
| CDC BRFSS state query | A Michigan 2024 overall query returned different values for current asthma and ever-diagnosed asthma. Use the question code in addition to geography, subgroup, and year. [State dataset](https://data.cdc.gov/Behavioral-Risk-Factors/Behavioral-Risk-Factor-Surveillance-System-BRFSS-P/dttw-5yxu) |
| PubMed and NIH RePORTER | PubMed returned four candidates for `NCT04719832[si]`, including a pooled paper covering more than one indication. RePORTER returned 200 on a read-only asthma project-title search and surfaced a pediatric grant among the first results. [Candidate paper](https://pubmed.ncbi.nlm.nih.gov/41461999/) · [RePORTER API](https://api.reporter.nih.gov/) |
| openFDA | `search=application_number:"BLA761458"&limit=1` returned 200 for EXDENSUR. [Application API](https://open.fda.gov/apis/drug/drugsfda/) |

## How a briefing request runs

1. **Next.js → FastAPI.** Route personal requests away from research before queueing, then validate the condition and optional county. The browser polls the accepted run ID for status and the worker’s current stage. It rechecks the same run after an interrupted wait.
2. **Worker → LangGraph → source adapters.** Load the pinned guideline pack and approved FDA fixture. Let the model select the bounded study search. The app validates tool arguments and controls provider filters, page budget, timeouts, and retries. An optional CDC panel reads an estimate for an explicitly selected geography. LangGraph reports guideline retrieval, trial search preparation and execution, optional county lookup, and briefing validation. The worker saves the stage under its active SQLite lease.
3. **Validate → persist → render.** Validate source references and preserve unknown fields. Keep registry no-match, provider failure, and dated saved-evidence states distinct. Save source versions, normalized returned records, and the verified brief per run. A retry reuses evidence already captured by that run. An explicit refresh creates a new run.
4. **Refine the same evidence.** Apply the Phase 3 filter to the saved candidate set, then recompute trial counts and linked organization roles. If only a shortlist was loaded, identify the count as a shortlist count. Keep normalized session scope and filters separate from run evidence. Exclude registry contact details from model context.

## What the sources leave open

| Analyst question | Evidence needed |
| --- | --- |
| Is this therapy FDA approved for the exact use? | FDA approval record or approved label. Treat a missing match as unknown. This is the required extra source. |
| Is the brief current, and does it reflect how our system treats patients? | Review current guidance by jurisdiction. NHLBI’s update covers selected topics. GINA is a more recent international reference, subject to reuse review before indexing. Actual local practice requires authorized aggregate utilization data. [NHLBI scope](https://www.nhlbi.nih.gov/health-topics/asthma-management-guidelines-2020-updates/faqs) · [GINA 2026](https://ginasthma.org/2026-gina-strategy-report/) |
| Is one option more effective or safer? | Analyze posted trial results and relevant publications with matching populations, endpoints, comparators, and follow-up. Keep unsupported comparisons out of the demo. [ClinicalTrials.gov record guide](https://clinicaltrials.gov/study-basics/how-to-read-study-record) |
| Who owns the asset or could be a partner? | Company filings, licensing disclosures, or commercial data with agreed rights. Trial sponsorship and NIH funding establish specific roles that the briefing can display. |
| Should we invest in capacity or change the formulary? | Local catchment, referral and capacity figures, payer or formulary constraints, and economics. CDC prevalence is a geographic estimate. Public CMS data cover defined program populations. [CDC methods](https://www.cdc.gov/places/methodology/index.html) · [CMS data coverage](https://www.cms.gov/data-research/cms-data/learn-more-about-cms-data) |

Build the ClinicalTrials.gov adapter, reviewed NHLBI pack, and one FDA fixture first. Add CDC when geographic burden becomes a briefing requirement. The probes verified upstream responses and fields. The application wiring and browser flow remain to be implemented and tested.
