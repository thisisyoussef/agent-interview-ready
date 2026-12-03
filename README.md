# Agent interview workspace

This folder is prepared for the live prompt; it is not a prebuilt solution.

## Before the session

1. Free at least 10 GB of disk space. Run `df -h .` to check.
2. Add one model provider key to the private `.env` file: `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`. Codex and Claude Code sign-in does not automatically provide API keys to LangGraph.
3. Run `./scripts/readiness.sh`.
4. Open this folder in Codex and Claude Code. Give them separate tasks once the prompt arrives.

## During the session

Start by restating the user's problem and success criteria. Ask one agent to build the smallest working backend; ask another to build the polished frontend and review the user flow. Integrate and run locally before adding advanced features. Use the rubric in `docs/interview-plan.md` to choose the next feature. Keep the app on screen and narrate visible behavior, business value, assumptions, and tradeoffs.

## Suggested run path after implementation

`uv sync` installs Python dependencies into `.venv`. Use `uv run` for backend and eval commands. A Next.js frontend can be generated in `frontend/` once the actual prompt is known. Qdrant local mode stores vectors in `.qdrant/` and needs no Docker or Qdrant account.
