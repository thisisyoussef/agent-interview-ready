# Product scope and architecture

## Set up healthcare briefing project

**Codex:** “The proposed first demo uses **U.S. adult asthma** to show how a strategy analyst can generate a cited briefing on standard of care, treatments in development, and the organizations involved.”

See the [briefing contract](../PRODUCT.md).

## Grill on healthcare briefing requirements

**User:** “A health system strategy team wants a tool that generates a structured briefing for a given medical condition, covering the current standard of care, emerging treatments in development, and key companies/institutions involved.”

**Codex:** “The current plan assumes a strategy analyst preparing for a service-line meeting, with adult asthma as the demo condition and U.S. scope for care and approvals.”

**User:** “Propose 2-4 architectures. The goal is a prototype with production in mind and architectural decisions that wouldnt limit future scalability and execution”

**Codex:** “I’d build **a modular FastAPI backend with one bounded LangGraph workflow** for the adult asthma demo. Keep the briefing logic callable from either an HTTP request or a future worker.”

**Codex:** “Build the adult asthma demo with ClinicalTrials.gov, NHLBI guidance, and one verified FDA approval record. CDC adds a useful view of community burden if the analyst selects a geography.”

See the [PRD](../PRD.md), [UX scripts](../UX_SCRIPTS.md), and [user stories](../USER_STORIES.md).

## Create briefing brand and client

**Codex:** “I named the tool **Scopeleaf** and created a violet logo that pairs a stylized page with a citation tab.”

**Codex:** “**Alder Reach Health** is the fictional client. Its strategy team is preparing for a respiratory service-line review and will use the adult asthma briefing to check current care, emerging treatments, and who’s involved.”
