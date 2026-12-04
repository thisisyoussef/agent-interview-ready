---
product_definition_contract: prd-ux-scripts:v1
document: prd
definition_id: adult-asthma-briefing-demo
revision: 1
implementation_status: ready
supersedes: none
confirmed_by: Youssef
confirmed_on: 2026-12-03
---

# Adult asthma briefing demo PRD

[UX scripts](UX_SCRIPTS.md) · [User stories](USER_STORIES.md)

## 1. Executive Summary

**Confirmed.** A health system strategy analyst enters “Asthma” before a respiratory service-line meeting. The browser returns a dated adult asthma brief covering current care, treatments in development, and the organizations involved.

### Core Value Proposition

The analyst can scan three takeaways, verify a claim in context, and narrow the pipeline without restating the condition.

## 2. Problem Statement

1. **Gathering the evidence takes time.** The analyst must connect guideline recommendations, trial records, and organization roles across sources.
2. **Findings need to stand up in the meeting.** A clinical lead needs to see what supports a claim and which population it applies to.

## 3. Vision and Mission

Help service-line teams prepare evidence-backed planning discussions. The demo proves one browser workflow for adult asthma.

## 4. Personas

- **Strategy-Analyst** is the primary user. They decide what to bring up at the meeting.
- **Clinical-Reviewer** is a secondary reader. They verify findings using the same brief and evidence controls.

## 6. The Core Unit

One on-screen brief per run. The header shows **Adult asthma**, the briefing date, and **U.S. care and approvals**. The pipeline states its separate trial-search scope, which includes eligible international studies. Lead with one takeaway per section. Include one cited **What to watch** item when the evidence supports it, such as a late-stage program to monitor.

## 7. Matching and Fulfillment

| Step | Demo behavior |
| --- | --- |
| Generate | Accept condition input, normalize asthma to adult asthma, and show progress until the brief or a recoverable error appears. |
| Read current care | Summarize the main guideline-backed care steps and the populations they apply to. |
| Scan treatments in development | Show a short, relevant shortlist with intervention, studied population, phase, registry status, record update date, and linked NCT ID. Keep unknown fields visible. |
| Identify organizations | Deduplicate lead sponsors and collaborators while preserving each role and its linked study records. |
| Verify a claim | Open supporting material beside the claim. Show the publisher, source date, retrieval timestamp, and link to the exact guideline section, approval evidence, or trial record. |
| Refine | “Show only phase 3 trials” keeps the session scope and shows an applied filter. The pipeline count and linked organization roles reflect the filtered studies. Clearing the filter restores the original view. Starting a new session clears scope and filters. |
| Recover | Keep supported sections visible. Distinguish missing guideline coverage, a successful empty trial search, and a registry outage. Label verified saved records with their date and offer retry on an outage. |

## 9. AI Capabilities and Hard Constraints

**Stated.** The model selects the read-only trial search. The app validates arguments and exposes the tool name, validated arguments, evidence mode, and result summary. Briefing assembly uses dated reviewed guideline context and validated live API results.

Citations that cannot be resolved against the run’s evidence, unsupported U.S. approval or efficacy claims, and incorrect sponsor or collaborator roles are defects. Personal diagnosis, dosing, and treatment selection requests receive a population-level redirect before research tools run. Use synthetic demo inputs and keep patient details out of provider requests, logs, and session memory.

## 10. Supply Model

**Stated.** Use dated public guideline context, ClinicalTrials.gov study records, and Drugs@FDA when making a U.S. approval claim. Confirm guideline edition, population, and reuse terms before publishing reviewed summaries. Use permitted excerpts or accurately attributed summaries. [Briefing evidence rules](PRODUCT.md#briefing-contract)

## 11. Admin and Operations

The demo operator verifies evidence mode, runs the pass/fail evals, and starts a fresh session before rehearsal. Label a recorded model trace as a replay. [Interview plan](docs/interview-plan.md)

## 12. Technical Architecture

**Stated.** Next.js renders the brief. FastAPI and Pydantic validate requests and responses. LangGraph runs the bounded research flow. The worker calls MedlinePlus, PubMed, openFDA, and ClinicalTrials.gov directly. The app owns citation validation and stores only normalized scope and filters per session.

## 13. Success Metrics

**Demo pass.** The analyst can open a supporting care citation and apply a Phase 3 follow-up without restating the condition. The browser walkthrough also shows the validated trial call, population-level redirect, and eval results.

| Category | Metric | Why it matters |
| --- | --- | --- |
| Pilot efficiency | Time from condition entry to a reviewed brief | Measures the analyst's workflow. |
| Pilot evidence quality | Share of sampled material claims a reviewer can verify | Measures whether the brief stands up to review. |

## 14. Roadmap

1. Generate and verify one adult asthma brief through the browser.
2. Demonstrate evidence inspection, Phase 3 memory, recovery, and the guardrail.
3. Capture eval results and rehearse the interview flow.

## 15. Open Decisions

| Decision | Status | What it blocks | Evidence needed |
| --- | --- | --- | --- |
| Exact guideline editions and passages | Open until sources are checked | Reviewed summary publication and care claim verification | Applicable editions, reuse terms, and supporting passages |

### Omitted sections

| Section | Reason omitted | Implementation impact |
| --- | --- | --- |
| §5 | Pricing is outside this interview demo. | The demo has no checkout. |
| §8 | The demo has one experience for both personas. | The demo has no upgrade flow. |

## 16. Risks and Mitigations

| Risk | Signal | Mitigation | Owner/status |
| --- | --- | --- | --- |
| Incomplete or stale evidence | Missing coverage, registry outage, or saved data | Show the affected section status and saved evidence date. | Demo app |
| Overstated findings | Claim exceeds the cited population, trial record, or approval evidence | Validate citation IDs and check representative claims in evals. | Demo app and reviewer |

## 17. Out of Scope

Additional condition evidence packs, pediatric care, individual clinical recommendations, partner or market rankings, financial forecasts, exports, and sharing workflows.

## 18. Glossary

- **NCT ID** identifies a ClinicalTrials.gov study.
- **Registry status** describes the study’s state.
- **Reviewed brief** is a brief whose sampled material claims a reviewer has checked against their sources.
