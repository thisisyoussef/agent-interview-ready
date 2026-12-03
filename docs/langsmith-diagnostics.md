# Diagnose a briefing in LangSmith

An analyst submits a briefing in the browser. FastAPI places it in the local SQLite queue. When the worker claims it, the worker logs the local run ID and its LangSmith trace ID. Open that trace in the configured project and start with `briefing.worker_run`. Each claim attempt has its own trace. A reclaimed claim can restore previously collected evidence.

For a CLI lookup, use the same LangSmith credentials and project as the worker. With the CLI installed, run `langsmith trace get TRACE_ID --project PROJECT --include-io --include-metadata`. The default worker project is `agent-interview`.

## Trace field inventory

LangSmith records the span times, duration, and parent-child relationships. Every completed span reports a `status`. Failed spans add a stable code to the Errors view and to `outputs.error_code`.

| Span | Inputs | Outputs |
| --- | --- | --- |
| `briefing.worker_run` | Trace schema version, catalog condition ID, policy and evidence pack versions, county requested, lease attempt, seconds since enqueue, checkpoint present | Publication status and, for a published brief, registry and county status |
| `load_checkpoint`, `save_checkpoint`, `publish_run` | Lease attempt, registry mode, or target queue status, respectively | Restored or persisted flag when known. Invalid checkpoint, lease expiry, or write failure appears on the relevant span. |
| `briefing.workflow`, `collect_evidence` | Checkpoint present and, for collection, county requested | Checkpoint reuse on collection, model or default selection, provider operation outcomes, registry mode or status, study counts, and county status. Collection also shows candidate and guideline counts. The workflow shows care-claim and evidence counts. |
| `briefing.ingest_guidelines` | Catalog condition ID, versioned collection name, and expected pack size | Installed or reused index and guideline count |
| `retrieve_guidelines`, `qdrant.search` | Index configured, local Qdrant store, collection name, and search limit | Embedding and search outcomes, guideline count, returned point count, and count matched to reviewed evidence |
| `select_trial_tool`, `ollama.chat` | Offered tool and configured model | Model outcome, model or application-default selection, and the fixed arguments validated for the tool. Ollama reports selection or abstention, argument validation, and token counts when supplied. |
| `ollama.embed` | Configured model, ingestion or retrieval, text count | Vector count and dimensions |
| `search_trials`, `clinicaltrials.studies.phase2`, `clinicaltrials.studies.phase3`, optional `clinicaltrials.studies.na`, `clinicaltrials.version` | Validated condition and population, snapshot age limit, phase, page size, and shortlist limit on their respective spans | Per-phase candidates, eligible-study flag, selected count, and version timestamp presence. The parent reports live candidate count, operation outcomes, final registry mode, study count, and snapshot decision and age when applicable. |
| `clinicaltrials.studies.condition` | Page size and shortlist limit | Counts for the all-phase search used by open condition lookup |
| `medlineplus.health_topics`, `pubmed.search`, `pubmed.summaries`, `openfda.drug_labels` | Standard attempt inputs | Record counts or a coded source failure |
| `retrieve_county_burden`, `cdc.places` | County requested, measure configured, CDC dataset, measure, and estimate type | Available, no coverage, unavailable, or not requested on the parent. After a successful CDC response, the source span shows the estimate status. |
| `validate_brief` | Guideline and study counts, registry mode, county evidence present | Evidence count and citation validation result. A rejected contract includes a validation error count. |
| Every HTTP attempt | Attempt number, maximum attempts, timeout in seconds, and the operation inputs above | HTTP status if received, whether failure is retryable, actual retry decision, delay if retrying, and a safe failure code or decoded result summary |

The worker sends catalog scope, fixed catalog search arguments, configured model labels, counts, and outcomes to LangSmith. The search terms and generated IDs for open conditions are excluded from traces. County FIPS, prompts, model responses, vectors, evidence records, queue IDs, lease tokens, and exception text stay local. Native LangGraph payload tracing is disabled. Frontend-only filters and API requests rejected before enqueue do not produce worker traces.

## Find the cause

1. **The browser run is slow or never finishes.** Check the worker trace ID in the worker log. Compare `job_age_seconds` with the root and provider span durations. On a lease reclaim, check `lease_attempt` and `load_checkpoint`. If the graph completed, look at `publish_run` and the root's `publication_status` to verify the queue write.
2. **Current care is missing.** Open `retrieve_guidelines`. An embedding failure skips Qdrant. A registry-only profile skips guideline search. If embedding succeeds, inspect `qdrant.search` for a failed query, zero returned points, or points that did not match the reviewed pack. Check the latest `briefing.ingest_guidelines` trace for collection setup.
3. **The application chose the tool by default.** Read `select_trial_tool.model_outcome` and the associated `ollama.chat` attempts. `empty_response` means Ollama returned no structured decision. An explicit abstention appears as a successful HTTP attempt with `decision: abstained`. An `invalid_response` indicates a decode or tool contract failure. Inspect `http_status` and the retry flags for provider errors.
4. **Studies or county evidence are missing.** Compare the Phase 2, Phase 3, and optional unphased spans independently. Zero candidates points to the registry query. Candidates with no eligible study point to the review filters. Eligible results with zero selections can occur when records were already selected. In `search_trials`, inspect `snapshot_decision` for a used, missing, or expired snapshot. Optional version failure leaves the registry timestamp unavailable. A successful CDC response with `no_coverage` indicates missing data for the requested estimate. An unconfigured county measure appears on the parent without a CDC attempt. An unavailable estimate points to the final CDC attempt.
5. **Evidence was collected but the briefing failed.** Open `validate_brief` for `invalid_brief` or `publish_run` for a rejected or failed write. Check child errors even when the worker published successfully. A retry or fallback can recover a failed child while leaving the root successful.

HTTP attempts use `http_<status>`, `timeout`, `transport_error`, `invalid_endpoint`, `empty_response`, and `invalid_response`. Follow an attempt with `will_retry: true` to its next sibling before treating it as the final result.
