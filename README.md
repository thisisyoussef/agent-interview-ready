# Healthcare strategy briefing

This workspace is set up for a live build from the healthcare interview prompt. The goal is a browser tool that gives a health system strategy analyst a cited briefing on a condition’s standard of care, treatments in development, and the organizations involved.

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
- `POST /runs` accepts a confirmed `conditionId`, such as `{"conditionId":"copd","countyFips":"26163"}`. The existing asthma name input remains valid, and the FIPS field is optional. The current scope is adults, U.S. care and approvals, and an international trial search. An accepted request returns HTTP 202, a run ID, and a Location header.
- `GET /runs/{id}` returns queued, running, completed, or failed status. A completed response has `brief.sections.standardOfCare`, `emergingTreatments`, `organizationsInvolved`, `regulatoryEvidence`, and `populationBurden`. Evidence entries are keyed by citation ID. The Next.js [run adapter](frontend/lib/run-contract.ts) validates these sections and citation types before the frontend renders the brief. Phase and status filters use the returned shortlist and its documented organization roles.
- `brief.scope` includes the confirmed condition and policy versions. `standardOfCare.status=unavailable` has an empty claims list. A null `regulatoryEvidence` means the app has no verified approval evidence in scope. Trial searches distinguish a live shortlist, zero eligible matches, outage, and dated fallback. CDC distinguishes available data, missing coverage, an unavailable provider, and no request.
- OpenAPI is served at `/docs` on port 8765. Source endpoints and gaps are documented in the [source integration note](docs/research/adult-asthma-source-integration.md).

### Runtime boundaries

The API and worker share a SQLite queue in `.briefing-state/`. The worker claims jobs under a lease and checkpoints normalized evidence before publishing the completed response. A reclaimed job can reuse its checkpoint for the same scope. Saved registry results are keyed by condition, population, jurisdiction, geography, and search-policy version. The schema migration keeps existing asthma jobs and briefings readable. The job runner allows two lease attempts and ignores writes from workers whose claims have expired. Qdrant local mode is owned by one worker process. A replicated deployment needs a shared database and a Qdrant server.

The LangGraph tool call uses local Ollama. The activity drawer labels application-default selection separately when Ollama is unavailable or returns no valid tool call. The brief projects reviewed claims and normalized records through Pydantic and validates citation references before publication. Trial and optional CDC data are fetched live. FDA approval examples come from fixed indication records in the asthma, COPD, and HFpEF packs. The pilot summaries need independent clinical review before wider use. The API runs on loopback for the single-user demo.

Set `BRIEFING_STATE_DIR` for a separate local queue and index, or `BRIEFING_API_URL` in the frontend when changing the API origin. Run backend checks with `uv run python -m pytest -q` and frontend checks with `npm --prefix frontend run typecheck`.

## Give Codex this kickoff prompt

> Read AGENTS.md, PRODUCT.md, and docs/interview-plan.md. Implement and verify the first browser-to-briefing slice for U.S. adult asthma. Confirm the model, embeddings, and source paths early. Then follow the plan through the single pitch slide and live-demo rehearsal. Keep the startup commands and verified handoff current so I can direct the build and explain it during the interview.
