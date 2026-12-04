# Healthcare strategy briefing workspace

Build a working condition briefing for a health system strategy team, a single client pitch slide, and a live demo the candidate can defend. Optimize for a polished, explainable end-to-end run within 2.5 hours. The candidate directs AI agents and narrates the work. Agents implement and verify it.

- Read [PRODUCT.md](PRODUCT.md) before changing briefing scope, evidence rules, or user-facing behavior.
- Read the [interview plan](docs/interview-plan.md) when implementing, rehearsing, or preparing the slide. Use the [README](README.md) for environment checks and startup guidance.
- Use FastAPI and Pydantic at the API boundary, LangGraph for orchestration, direct public source APIs for live research, and React/Next.js for the web demo. Keep deployment local unless cloud deployment materially helps and credentials are ready.
- Use public, appropriately licensed evidence and synthetic demo inputs. Exclude patient records and identifying details from provider requests, logs, and memory. Keep `.env` local and redact secrets from all output.
- Demonstrate a model-selected tool call with validated arguments and a result, cited results from public source API calls, session memory across turns, a guardrail, and eval pass/fail evidence. Tie each capability to a visible analyst task.
- Verify the complete flow in the browser and check the slide in presentation view. Report automated checks, browser observations, and outstanding human rehearsal separately.

## Git and task sync

- Start by checking `git status --short --branch` and fetching `origin`. Read the relevant GitHub issue and any linked PR before editing. Use the existing task branch when appropriate. For new work, branch from `origin/main` as `codex/<issue-number>-<short-slug>`. Keep `main` merge-ready and update it with `git pull --ff-only` from a clean checkout. Preserve other work in a dirty or shared checkout and use a separate worktree when changes would overlap.
- Use [GitHub Issues](https://github.com/thisisyoussef/agent-interview-ready/issues) for task status, ownership, blockers, and verification. Look for an existing issue before opening one. Link the relevant story ID in [USER_STORIES.md](USER_STORIES.md) or deliverable in the [interview plan](docs/interview-plan.md). Those files own acceptance criteria. Update the issue at handoff or completion with the PR or commit, what was verified, and any remaining work or blocker.
- Stage intended paths and review the staged diff and `git diff --cached --check` before committing. Keep commits focused and run relevant checks. Keep credentials, local state, dependency caches, and private data out of Git, issues, and PRs. Use lockfiles for dependency changes.
- When publishing is in scope, push the task branch and open or update its PR. Use `Refs #N` for partial work and `Closes #N` only when merging will satisfy the issue. Record automated, browser, and human checks as applicable. Confirm tracker state before handing off. Keep issues open while acceptance work remains. Merge or rewrite shared history only with authorization.
- After pushing, query the exact destination branch on GitHub with `git ls-remote --exit-code origin refs/heads/<branch>`. Compare the returned commit SHA with `git rev-parse HEAD` for the checkout you pushed, or resolve the explicit source ref if you pushed a different ref. Report the verified branch and commit only after an exact match. If the query fails or the SHAs differ, report that the push could not be verified.
