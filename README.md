# Scopeleaf

Scopeleaf gives health system strategy analysts a cited briefing on current care, treatments in development, and the organizations involved. The interview demo uses Alder Reach Health, a fictional regional health system preparing for a respiratory service-line review.

[Client presentation](_deck/) · [AI chat history](ai-history/)

## Start here

1. Read [AGENTS.md](AGENTS.md) for agent instructions, [PRODUCT.md](PRODUCT.md) for the briefing contract, and the [interview plan](docs/interview-plan.md) for the build sequence, slide, and demo.
2. Run `./scripts/readiness.sh` to check tools, sign-ins, free disk, and whether the local `.env` has a model key. Codex and Claude Code sign-ins are separate from the application’s provider credentials. The script checks for key presence. A minimal model request verifies access when building.
3. Run `uv sync` to install backend dependencies. Use `uv run` for Python commands.

## Briefing evaluations

Run `uv run --locked python -m pytest -q tests/test_briefing_evals.py` for offline checks. The [evaluation set](docs/research/condition-briefing-evals.md) contains the evidence, failure examples, and review criteria for seven cases, including a phase 2 treatment falsely described as approved.

## Run the queued local demo

Install the Python and frontend dependencies and prefetch the local Ollama model.

```bash
uv sync
npm --prefix frontend ci
ollama pull qwen3:4b
```

With Ollama running, start these in three terminals from the repo root.

```bash
uv run uvicorn briefing.api:app --host 127.0.0.1 --port 8765 --no-access-log
uv run python -m briefing.worker
npm --prefix frontend run dev -- --hostname 127.0.0.1 --port 3000
```

Open the briefing on local port 3000. Enter a condition such as **Endometriosis**, confirm it when prompted, then open the **Live source evidence** in the brief. Quick Fill and **Browse condition examples** are starting points. **Heart failure** and **Diabetes** show subtype choices. Optionally enter **26163** for CDC PLACES estimates for asthma or COPD. Use `?demo=saved` for the labeled asthma fixture.

## FastAPI contract

- `GET /conditions?q=heart%20failure` returns subtype choices. For a new name the response returns a registry lookup option with the normalized display name and a deterministic condition ID. Omit `q` to browse examples.
- `POST /runs` accepts a catalog `conditionId`, such as `{"conditionId":"copd","countyFips":"26163"}`. For a new condition, submit both `conditionId` and `condition` from the selected option. Existing catalog aliases still work as name-only submissions. The FIPS field is optional. An accepted request returns HTTP 202, a run ID, and a Location header. The frontend sends a UUID `requestId` so a repeated submission for the same scope returns the existing run.
- `GET /runs/{id}` returns queued, running, completed, or failed status. A completed response has `brief.sections.standardOfCare`, `emergingTreatments`, `organizationsInvolved`, `regulatoryEvidence`, and `populationBurden`. Evidence entries are keyed by citation ID. The Next.js [run adapter](frontend/lib/run-contract.ts) validates these sections and citation types before the frontend renders the brief. Phase and status filters use the returned shortlist and its documented organization roles.
- A running response may include a `stage` for care and regulatory API calls, trial search preparation, registry search, optional county data retrieval, or briefing validation. The worker writes each stage when the corresponding work begins. Stages are tied to the current lease and are cleared on reclaim or completion.
- The browser polls the run for its current phase and `estimatedSecondsRemaining`. A queued estimate covers generation once the worker starts. During generation the API recalculates it from the current phase's elapsed time and the remaining phase budgets. A value of zero means the phase exceeded its estimate. The UI keeps reporting the current phase and can show a new estimate when the worker advances. Completed and failed runs have no ETA.
- `standardOfCare` reports `insufficient_evidence` when a scope has no reviewed care summary. PubMed and MedlinePlus results remain available for source review where returned. `sections.collectedEvidence` contains the generated pack's collection time, policy version, and per-provider status and citation IDs. Collected literature and drug labels support source review. The reviewed care and FDA sections require applicability and indication review.
- `activity.outcomes` records the per-source results. Expand an API call in Research activity to see its method, endpoint, safe request parameters, HTTP status, and the response fields or linked records captured for that run. A retried request shows each attempt. The panel displays normalized results and excludes raw provider bodies and model prompts. The registry reports `partial` when an applicable registry page fails and another returns usable studies. `no_matches` requires all requested pages to complete. When a search fails and there are no usable live studies, the briefing shows a dated saved shortlist if available or reports an outage. CDC distinguishes available, no coverage, unavailable, and not requested.
- OpenAPI is served at `/docs` on port 8765. Source endpoints and gaps are documented in the [source integration note](docs/research/adult-asthma-source-integration.md).

### Runtime boundaries

The API and worker share a SQLite queue in `.briefing-state/`. The worker claims jobs under a lease and checkpoints normalized evidence and operation outcomes before publishing the completed response. A reclaimed job can reuse its checkpoint for the same scope. Saved registry results are keyed by condition, population, jurisdiction, geography, and registry search-policy version. The fallback uses complete live shortlists from the last seven days. The job runner allows two lease attempts and ignores writes from workers whose claims have expired. A replicated deployment needs a shared queue database.

For a catalog condition, LangGraph asks local Ollama for a schema-constrained decision and validates its arguments before running the phase-specific trial searches. For a new condition, the worker uses the confirmed name as a literal ClinicalTrials.gov query across phases. It shows a bounded shortlist of active or planned treatment studies with adult eligibility. The activity drawer identifies the route used.

For every newly executed briefing, the worker calls MedlinePlus, PubMed, and openFDA concurrently. It attaches dated, reviewed guideline and approval summaries by exact eligible scope. It matches topic titles or MedlinePlus aliases, checks PubMed publication types and titles, and links relevant openFDA label excerpts to DailyMed. The run checkpoint stores the pack with the original retrieval times. A refresh creates a new pack. Each source contributes independently, and Pydantic validates the assembled citations before the worker publishes the brief. Local pilot care and approval summaries still carry a pending clinical review label. [MedlinePlus health topics](https://medlineplus.gov/about/developers/webservices/) · [PubMed E-utilities](https://www.ncbi.nlm.nih.gov/sites/books/NBK25499/) · [openFDA drug labels](https://open.fda.gov/apis/drug/label/)

Set `BRIEFING_STATE_DIR` for a separate local queue, or `BRIEFING_API_URL` in the frontend when changing the API origin. Run backend checks with `uv run python -m pytest -q` and frontend checks with `npm --prefix frontend run typecheck`.

### Hosted demo

GitHub `main` triggers independent production deployments for the Vercel frontend and the Railway `briefing-api` service. After a merge, check that both active deployments report the same commit as `main` and confirm the Railway `/health` endpoint returns HTTP 200.

The public browser sends live briefing requests to Vercel’s same-origin API route. That route forwards them with server-side authorization to a single Railway service. Railway runs the FastAPI API, the queue worker, and Ollama in one container. The Railway volume mounted at `/data` holds the SQLite queue and Ollama model downloads. Keep the service at one replica. The entrypoint fetches the tool-selection model if missing before opening the API port. Set `PORT=8080` on Railway and configure a deployment health check at `/health` with a 900-second startup window for first-time model downloads.

Set `BRIEFING_API_TOKEN` as a secret on Railway and as a server-only production variable on Vercel. Set `BRIEFING_API_URL` on Vercel to the Railway HTTPS origin. The API requires the shared bearer token to resolve conditions, submit runs, or read results, and accepts up to 20 new runs per hour. All confirmed condition names can use live public evidence collection. The hosted deployment serves the bundled reviewed evidence for adult asthma. The other bundled care and approval summaries stay in the local workflow pending independent clinical review. The original public `?demo=1` link opens live generation once both Vercel variables are set. Use `?demo=saved` for the labeled saved scenarios.

### Tracing and source retries

Set `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY`, and optionally `LANGSMITH_PROJECT` (defaults to `agent-interview`) in the worker's local `.env`, then restart the worker. A worker log line maps the local run ID to its LangSmith trace ID. Open that trace to follow the claim through its graph stages, source attempts, and final queue write. See the [trace field inventory and diagnosis guide](docs/langsmith-diagnostics.md).

Each read-only source operation can make two total calls. A transport error, timeout, HTTP 408/429/5xx, an invalid response, or missing required output triggers one retry after 250 ms. Other HTTP failures stop immediately. A completed search with zero eligible records returns an empty result. The curated trial searches request separate pages by phase, while open lookup requests one all-phase page. Both check the registry processing timestamp separately. If a requested trial page fails with no usable live studies, the brief uses an eligible dated snapshot or reports an outage. The pack reports each public source's outcome separately. Unlisted condition names are excluded from Ollama and LangSmith.

## Give Codex this kickoff prompt

> Read AGENTS.md, PRODUCT.md, and docs/interview-plan.md. Implement and verify the first browser-to-briefing slice for U.S. adult asthma. Confirm the model and live source API calls early. Then follow the plan through the interactive client pitch and live-demo rehearsal. Keep the startup commands and verified handoff current so I can direct the build and explain it during the interview.
