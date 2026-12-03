# Scopeleaf

Scopeleaf gives health system strategy analysts a cited briefing on current care, treatments in development, and the organizations involved. The interview demo uses Alder Reach Health, a fictional regional health system preparing for a respiratory service-line review.

[Client presentation](_deck/) · [AI chat history](ai-history/)

## Start here

1. Read [AGENTS.md](AGENTS.md) for agent instructions, [PRODUCT.md](PRODUCT.md) for the briefing contract, and the [interview plan](docs/interview-plan.md) for the build sequence, slide, and demo.
2. Run `./scripts/readiness.sh` to check tools, sign-ins, free disk, and whether the local `.env` has a model key. Codex and Claude Code sign-ins are separate from the application’s provider credentials. The script checks for key presence. A minimal model and embedding request verifies access when building.
3. Run `uv sync` to install backend dependencies. Use `uv run` for Python commands. Qdrant local mode can store vectors in the ignored `.qdrant/` directory.

## Briefing evaluations

Run `uv run --locked python -m pytest -q tests/test_briefing_evals.py` for offline checks. The [evaluation set](docs/research/condition-briefing-evals.md) contains the evidence, failure examples, and review criteria for seven cases, including a phase 2 treatment falsely described as approved.

## Run the queued local demo

Install the Python and frontend dependencies and prefetch the local Ollama models.

```bash
uv sync
npm --prefix frontend ci
ollama pull qwen3:4b
ollama pull nomic-embed-text
```

With Ollama running, start these in three terminals from the repo root.

```bash
uv run uvicorn briefing.api:app --host 127.0.0.1 --port 8765 --no-access-log
uv run python -m briefing.worker
npm --prefix frontend run dev -- --hostname 127.0.0.1 --port 3000
```

Open the briefing on local port 3000 and use Quick Fill or **Browse supported conditions**. Asthma, COPD, HFpEF, type 2 diabetes, and chronic kidney disease have guideline and FDA evidence. The other 12 conditions in the local catalog have ClinicalTrials.gov coverage. Enter **heart failure** or **diabetes** to see subtype choices. Optionally enter **26163** for CDC PLACES estimates for asthma or COPD. The worker installs the bundled guideline packs in local Qdrant. To ingest ahead of time, run `uv run python -m briefing.worker --ingest-only` before starting the worker. The optional `?demo=1` recovery scenarios use a labeled asthma fixture. See the [design library](docs/design/README.md) for UI references.

## FastAPI contract

- `GET /conditions?q=heart%20failure` returns labeled choices and evidence coverage. Omit `q` to browse the catalog.
- `POST /runs` accepts a confirmed `conditionId`, such as `{"conditionId":"copd","countyFips":"26163"}`. The existing asthma name input remains valid, and the FIPS field is optional. The current scope is adults, U.S. care and approvals, and an international trial search. An accepted request returns HTTP 202, a run ID, and a Location header. The frontend sends a UUID `requestId` so a repeated submission for the same scope returns the existing run.
- `GET /runs/{id}` returns queued, running, completed, or failed status. A completed response has `brief.sections.standardOfCare`, `emergingTreatments`, `organizationsInvolved`, `regulatoryEvidence`, and `populationBurden`. Evidence entries are keyed by citation ID. The Next.js [run adapter](frontend/lib/run-contract.ts) validates these sections and citation types before the frontend renders the brief. Phase and status filters use the returned shortlist and its documented organization roles.
- A running response may include a `stage` for guideline retrieval, trial search preparation, registry search, optional county data retrieval, or briefing validation. The worker writes each stage when the corresponding work begins. Stages are tied to the current lease and are cleared on reclaim or completion.
- The browser polls the run for its current phase and `estimatedSecondsRemaining`. A queued estimate covers generation once the worker starts. During generation the API recalculates it from the current phase's elapsed time and the remaining phase budgets. A value of zero means the phase exceeded its estimate. The UI keeps reporting the current phase and can show a new estimate when the worker advances. Completed and failed runs have no ETA.
- `standardOfCare` reports `insufficient_evidence` when Qdrant returns no usable passages and `unavailable` when the retrieval path fails. Both return empty claims. The registry reports `partial` when a registry page fails and another returns usable studies. `no_matches` requires all requested pages to complete. When a search fails and there are no usable live studies, the briefing shows a dated saved shortlist if available or reports an outage. CDC distinguishes available, no coverage, unavailable, and not requested.
- `activity.outcomes` records the result of each run operation. Research activity shows the Ollama query embedding and tool selection, Qdrant guideline search, separate Phase 2, Phase 3, and optional searches for studies without an applicable phase, registry processing timestamp, and optional CDC estimate. Missing model output uses the application’s validated search arguments. FDA evidence comes from the reviewed record.
- OpenAPI is served at `/docs` on port 8765. Source endpoints and gaps are documented in the [source integration note](docs/research/adult-asthma-source-integration.md).

### Runtime boundaries

The API and worker share a SQLite queue in `.briefing-state/`. The worker claims jobs under a lease and checkpoints normalized evidence and operation outcomes before publishing the completed response. A reclaimed job can reuse its checkpoint for the same scope. Saved registry results are keyed by condition, population, jurisdiction, geography, and registry search-policy version. The fallback uses complete live shortlists from the last seven days. The job runner allows two lease attempts and ignores writes from workers whose claims have expired. Qdrant local mode is owned by one worker process. A replicated deployment needs a shared database and a Qdrant server.

LangGraph asks local Ollama for a schema-constrained trial search decision. Ollama chooses whether to issue the search and returns its arguments. The app validates the decision against the confirmed condition and executes the selected search. The activity drawer labels application-default selection separately when Ollama is unavailable or returns no valid tool call. The brief projects reviewed claims and normalized records through Pydantic and validates citation references before publication. Trial and optional CDC data are fetched live. FDA examples come from pinned, indication-specific records. The pilot care and approval summaries are visible in the local demo with a pending clinical review label. Independent clinical review is required before wider use. The API runs on loopback.

Set `BRIEFING_STATE_DIR` for a separate local queue and index, or `BRIEFING_API_URL` in the frontend when changing the API origin. Run backend checks with `uv run python -m pytest -q` and frontend checks with `npm --prefix frontend run typecheck`.

### Hosted demo

The public Vercel frontend sends run requests from its server actions to a single Railway service. Railway runs the FastAPI API, the queue worker, and Ollama in one container. The Railway volume mounted at `/data` holds the SQLite queue, local Qdrant collection, and model downloads. Keep the service at one replica. The entrypoint fetches missing models and ingests the guideline pack before opening the API port. Set `PORT=8080` on Railway and configure a deployment health check at `/health` with a 900-second startup window for first-time model downloads.

Set `BRIEFING_API_TOKEN` as a secret on Railway and as a server-only production variable on Vercel. Set `BRIEFING_API_URL` on Vercel to the Railway HTTPS origin. The API requires the shared bearer token to resolve conditions, submit runs, or read results. The hosted demo serves only adult asthma and accepts up to 20 new runs per hour. The other condition packs stay in the local workflow pending independent clinical review. The original public `?demo=1` link opens live generation once both Vercel variables are set. Use `?demo=saved` for the labeled saved scenarios.

### Tracing and source retries

Set `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY`, and optionally `LANGSMITH_PROJECT` (defaults to `agent-interview`) in the worker's local `.env`, then restart the worker. A worker log line maps the local run ID to its LangSmith trace ID. Open that trace to follow the claim through its graph stages, source attempts, and final queue write. See the [trace field inventory and diagnosis guide](docs/langsmith-diagnostics.md).

Each read-only source operation can make two total calls. A transport error, timeout, HTTP 408/429/5xx, an invalid response, or missing required output triggers one retry after 250 ms. Other HTTP failures stop immediately. The trial search makes distinct Phase 3 and Phase 2 page requests, an optional page for studies without an applicable phase, and a registry-version request. The retry limit applies separately to each request within a worker execution. If a phase still fails, the briefing keeps studies from the other phase. If a phase fails and no usable live studies remain, the briefing uses an eligible dated snapshot or reports an outage. A completed search with zero eligible studies does not trigger a retry. Version failure leaves the timestamp unknown. Ollama tool-selection failure uses labeled default arguments, and unavailable guideline or CDC sources retain their existing section statuses.

## Give Codex this kickoff prompt

> Read AGENTS.md, PRODUCT.md, and docs/interview-plan.md. Implement and verify the first browser-to-briefing slice for U.S. adult asthma. Confirm the model, embeddings, and source paths early. Then follow the plan through the interactive client pitch and live-demo rehearsal. Keep the startup commands and verified handoff current so I can direct the build and explain it during the interview.
