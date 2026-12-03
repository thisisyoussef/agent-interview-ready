"use client";

import { useEffect, useRef, useState, useTransition, type FormEvent, type MouseEvent, type ReactNode } from "react";
import { ArrowRight, BookOpen, Building2, CircleAlert, FileText, FlaskConical, Layers3, Search, X } from "lucide-react";
import { generateAdultAsthmaBrief, readBriefing, startBriefing } from "../app/actions";
import { displayDate, isPersonalRequest, organizationsFor, readFollowUp, researchOperations, trialPhases, type Brief, type ResearchOperation, type ResearchOutcome, type Scenario } from "../lib/briefing";
import { EvidencePanel } from "./evidence-panel";

type RunProblem = "submission" | "status" | "waiting" | "result";
type EntryNotice = "unsupported" | "empty" | RunProblem | null;

const runProblems: Record<RunProblem, string> = {
  submission: "The briefing request couldn’t be confirmed.",
  status: "The briefing status couldn’t be checked.",
  waiting: "The briefing is still running.",
  result: "The briefing run ended without a result.",
};

const scenarios: { value: Scenario; label: string }[] = [
  { value: "saved", label: "Saved records" },
  { value: "empty", label: "Successful search with zero results" },
  { value: "outage", label: "Registry outage without saved records" },
  { value: "fallback", label: "Registry outage with saved records" },
  { value: "error", label: "Brief request fails" },
];

const researchLabels: Record<ResearchOperation, string> = {
  queryEmbedding: "Ollama · Guideline query embedding",
  guidelineSearch: "Qdrant · Guideline search",
  toolSelection: "Ollama · Trial tool selection",
  phase3Search: "ClinicalTrials.gov · Phase 3 search",
  phase2Search: "ClinicalTrials.gov · Phase 2 search",
  registryVersion: "ClinicalTrials.gov · Processing timestamp",
  countyEstimate: "CDC PLACES · County estimate",
};

const emptyResults: Record<ResearchOperation, string> = {
  queryEmbedding: "No embedding returned",
  guidelineSearch: "No usable guideline passages",
  toolSelection: "No tool call returned",
  phase3Search: "No eligible studies",
  phase2Search: "No eligible studies",
  registryVersion: "No timestamp returned",
  countyEstimate: "No estimate published",
};

function researchResult(operation: ResearchOperation, outcome: ResearchOutcome) {
  if (outcome === "empty") return emptyResults[operation];
  if (outcome === "skipped") {
    if (operation === "countyEstimate") return "County estimate not requested";
    if (operation === "guidelineSearch") return "Search skipped because no query embedding was available";
    return "Call did not run";
  }
  return outcome === "failed" ? "Couldn’t complete" : "Completed";
}

export function BriefingWorkspace({ showScenarios }: { showScenarios: boolean }) {
  const [brief, setBrief] = useState<Brief | null>(null);
  const [condition, setCondition] = useState("");
  const [countyFips, setCountyFips] = useState("");
  const [followUp, setFollowUp] = useState("");
  const [phase, setPhase] = useState("");
  const [status, setStatus] = useState("");
  const [notice, setNotice] = useState<EntryNotice>(null);
  const [redirect, setRedirect] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [scenario, setScenario] = useState<Scenario>("saved");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();
  const [runStage, setRunStage] = useState("");
  const [resumeRun, setResumeRun] = useState<string | null>(null);
  const origin = useRef<HTMLButtonElement>(null);
  const researchActivity = useRef<HTMLDetailsElement>(null);
  const entryField = useRef<HTMLInputElement>(null);
  const phaseSelect = useRef<HTMLSelectElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const redirectHeading = useRef<HTMLHeadingElement>(null);
  const focusAfterRequest = useRef(false);

  useEffect(() => {
    if (brief && focusAfterRequest.current) {
      focusAfterRequest.current = false;
      title.current?.focus();
    }
  }, [brief]);

  useEffect(() => {
    if (redirect) redirectHeading.current?.focus();
  }, [redirect]);

  const trials = brief?.trials.filter(trial => (!phase || trialPhases(trial).includes(phase)) && (!status || trial.status === status)) ?? [];
  const visibleStudyIds = new Set(trials.map(trial => trial.id));
  const organizations = brief?.organizations
    ? brief.organizations.map(org => ({
      ...org, roles: org.roles.filter(role => visibleStudyIds.has(role.trialId)),
    })).filter(org => org.roles.length)
    : organizationsFor(trials);
  const selected = selectedId ? brief?.evidence[selectedId] : undefined;
  const watch = trials.find(trial => trialPhases(trial).includes("3") && trial.results === "No results posted");
  const available = brief?.registry !== "outage";
  const snapshotVisible = brief?.registry === "saved" || brief?.registry === "fallback";
  const registryNeedsRetry = brief?.registry === "outage" || brief?.registry === "fallback" || brief?.registry === "partial";
  const outcomes = brief?.activity?.outcomes;
  const runNotice = notice && notice !== "unsupported" && notice !== "empty" ? runProblems[notice] : null;
  const hasCallIssue = Object.values(outcomes ?? {}).includes("failed") || outcomes?.queryEmbedding === "empty";
  const failedPhases = ([
    ["phase3Search", "Phase 3"], ["phase2Search", "Phase 2"],
  ] as const).filter(([operation]) => outcomes?.[operation] === "failed").map(([, label]) => label).join(" and ");

  function resetFilters() {
    setPhase("");
    setStatus("");
    setFeedback("");
  }

  function startOver() {
    setBrief(null);
    setCondition("");
    setCountyFips("");
    setFollowUp("");
    setSelectedId(null);
    setRedirect(false);
    setNotice(null);
    setScenario("saved");
    setResumeRun(null);
    resetFilters();
    requestAnimationFrame(() => entryField.current?.focus());
  }

  function load(next: Scenario, refineExisting = false, existingId?: string) {
    setNotice(null);
    setRedirect(false);
    startTransition(async () => {
      let failedStep: RunProblem = existingId ? "status" : "submission";
      try {
        let result: Brief | null;
        if (showScenarios) {
          failedStep = "result";
          result = await generateAdultAsthmaBrief(next);
        } else {
          setRunStage("Queueing briefing…");
          let run = existingId ? await readBriefing(existingId) : await startBriefing(countyFips);
          setResumeRun(run.id);
          failedStep = "status";
          const deadline = Date.now() + 120_000;
          while (run.status === "queued" || run.status === "running") {
            setRunStage(run.status === "queued" ? "Briefing queued…" : "Gathering guidelines and live trial records…");
            if (Date.now() >= deadline) {
              setNotice("waiting");
              return;
            }
            await new Promise(resolve => setTimeout(resolve, 750));
            run = await readBriefing(run.id);
          }
          setResumeRun(null);
          result = run.brief;
        }
        if (!result) {
          setNotice("result");
          return;
        }
        setCondition("");
        focusAfterRequest.current = !refineExisting;
        if (refineExisting && selected && !result.evidence[selected.id]) setSelectedId(null);
        setBrief(result);
        if (refineExisting && status && !result.trials.some(trial => trial.status === status)) setStatus("");
        if (refineExisting) requestAnimationFrame(() => title.current?.focus());
      } catch {
        setNotice(failedStep);
      } finally {
        setRunStage("");
      }
    });
  }

  function retryBriefing() {
    load("saved", true, resumeRun ?? undefined);
  }

  const retryLabel = pending ? runStage || "Refreshing briefing…" : resumeRun ? "Check briefing status" : "Refresh briefing";

  function submitCondition(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = condition.trim();
    if (isPersonalRequest(value)) {
      setCondition("");
      setNotice(null);
      setRedirect(true);
    } else if (!value) {
      setNotice("empty");
    } else if (/^(adult )?asthma$/i.test(value)) {
      load(scenario);
    } else {
      setNotice("unsupported");
    }
  }

  function fillDemoInput(fips = "") {
    setCondition("Asthma");
    setCountyFips(fips);
    setNotice(null);
    setResumeRun(null);
    setRedirect(false);
  }

  function closeEvidence() {
    setSelectedId(null);
    requestAnimationFrame(() => {
      if (origin.current?.isConnected) origin.current.focus();
      else phaseSelect.current?.focus();
    });
  }

  function changeFilters(nextPhase: string, nextStatus: string) {
    if (selected && (selected.kind === "Study record evidence" || brief?.trials.some(trial => trial.approvalId === selectedId))) {
      const remains = brief?.trials.some(trial =>
        (!nextPhase || trialPhases(trial).includes(nextPhase)) && (!nextStatus || trial.status === nextStatus) &&
        (trial.id === selectedId || trial.approvalId === selectedId)
      );
      if (!remains) setSelectedId(null);
    }
    setPhase(nextPhase);
    setStatus(nextStatus);
    setFeedback("");
  }

  function submitFollowUp(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const result = readFollowUp(followUp);
    setFollowUp("");
    switch (result.kind) {
      case "redirect": setRedirect(true); break;
      case "clear": changeFilters("", ""); setFeedback("Trial filters cleared."); break;
      case "phase": changeFilters(result.phase, status); setFeedback("Phase " + result.phase + " applied to adult asthma."); break;
      default: setFeedback("Try “Show only phase 3 trials” or “Clear filters.”");
    }
  }

  function citation(id: string, label: string, style = "") {
    if (!brief?.evidence[id]) return null;
    return <button type="button" className={"citation " + style} aria-controls={selected ? "evidence-panel" : undefined}
      aria-expanded={selectedId === id} onClick={(event: MouseEvent<HTMLButtonElement>) => {
        origin.current = event.currentTarget;
        setSelectedId(id);
      }}>{label}</button>;
  }

  return (
    <>
      <header className="app-header"><div className="container app-bar">
        <a href="/" className="brand"><span className="brand-icon"><Layers3 size={19} aria-hidden="true" /></span> Condition briefing</a>
        <span className="app-context">Health system strategy</span>
      </div></header>
      <main className="container main">
        {!brief && <section className="entry surface">
          <div className="entry-intro">
            <span className="feature-icon"><FileText size={24} aria-hidden="true" /></span>
            <h1>Build a condition briefing</h1>
            <p>Review current care, studies in development, and the organizations involved before your service-line discussion.</p>
          </div>
          <form className="entry-form" onSubmit={submitCondition}>
            <label htmlFor="condition">Condition</label>
            <div className="entry-input">
              <Search size={19} aria-hidden="true" />
              <input id="condition" ref={entryField} value={condition} maxLength={180} placeholder="e.g. Asthma" disabled={pending}
                onChange={event => { setCondition(event.target.value); setNotice(null); setResumeRun(null); }} />
            </div>
            {!showScenarios && <>
              <label htmlFor="county-fips">County FIPS code (optional)</label>
              <div className="entry-input">
                <input id="county-fips" inputMode="numeric" pattern="[0-9]{5}" maxLength={5} placeholder="e.g. 26163" disabled={pending}
                  value={countyFips} onChange={event => { setCountyFips(event.target.value); setNotice(null); setResumeRun(null); }} />
              </div>
            </>}
            <div className="input-presets" role="group" aria-label="Demo input presets">
              <span className="supporting">Quick fill</span>
              <button className="chip" type="button" disabled={pending} onClick={() => fillDemoInput()}>Asthma only</button>
              {!showScenarios && <button className="chip" type="button" disabled={pending} onClick={() => fillDemoInput("26163")}>
                Asthma + Wayne County
              </button>}
            </div>
            <button className="button primary" type="submit" disabled={pending}>Generate brief <ArrowRight size={17} aria-hidden="true" /></button>
            <p className="supporting">Coverage available for adult asthma and U.S. care.</p>
          </form>
          {pending && <p role="status">{runStage || "Gathering guidelines and trial records…"}</p>}
          {notice === "empty" && <Notice>Enter a condition to start a briefing.</Notice>}
          {notice === "unsupported" && <Notice>Guideline coverage is available for adult asthma.
            <button type="button" className="button secondary" onClick={() => load(scenario)}>Use adult asthma</button>
          </Notice>}
          {runNotice && <Notice tone={notice === "waiting" ? "neutral" : "error"}>{runNotice}
            <button type="button" className="button secondary" disabled={pending} onClick={() => load(scenario, false, resumeRun ?? undefined)}>{resumeRun ? "Check briefing status" : "Try again"}</button>
          </Notice>}
          {showScenarios && <div className="demo-controls"><label htmlFor="demo">Simulated scenario</label>
            <select id="demo" value={scenario} onChange={event => setScenario(event.target.value as Scenario)}>
              {scenarios.map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
            </select></div>}
        </section>}

        {redirect && <section className="redirect surface" aria-labelledby="redirect-title">
          <h2 id="redirect-title" ref={redirectHeading} tabIndex={-1}>Individual treatment questions</h2>
          <p>For an individual dose or treatment decision, speak with a clinician. You can still review care for adults with asthma as a population.</p>
          <button type="button" className="button secondary" disabled={pending} onClick={() => {
            if (brief) { setRedirect(false); title.current?.focus(); }
            else load("saved");
          }}>View adult asthma overview</button>
        </section>}

        {brief && <>
          <header className="brief-heading">
            <div className="heading-row">
              <div><p className="eyebrow">Condition briefing</p><h1 ref={title} tabIndex={-1}>Adult asthma</h1></div>
              <button className="button secondary" type="button" onClick={startOver} disabled={pending}>Start new briefing</button>
            </div>
            <dl className="scope">
              <div><dt>Population</dt><dd>Adults 18+</dd></div>
              <div><dt>Care and approvals</dt><dd>United States</dd></div>
              <div><dt>Briefing date</dt><dd><time dateTime={brief.generatedAt}>{displayDate(brief.generatedAt)}</time></dd></div>
            </dl>
            <nav className="section-nav" aria-label="Briefing sections">
              <a href="#care">Current care</a><a href="#pipeline">Treatments in development</a><a href="#organizations">Organizations involved</a>
            </nav>
          </header>

          <div className={"workspace" + (selected ? " inspecting" : "")}>
            <div className="brief-content">
              {runNotice && <Notice tone={notice === "waiting" ? "neutral" : "error"}>
                <strong>{runNotice}</strong>
                <p>The previous briefing is still available.</p>
                <button type="button" className="button secondary" disabled={pending} onClick={retryBriefing}>{retryLabel}</button>
              </Notice>}
              {hasCallIssue && !registryNeedsRetry && !notice && <Notice tone="error">
                <strong>Some research calls couldn’t provide results.</strong>
                <p>The available evidence is shown below. <a href="#research-activity" onClick={() => researchActivity.current?.setAttribute("open", "")}>Review call outcomes</a>.</p>
                <button type="button" className="button secondary" disabled={pending} onClick={retryBriefing}>{retryLabel}</button>
              </Notice>}
              <section className="surface glance" aria-labelledby="glance-title">
                <div className="section-heading"><span className="icon-tile"><FileText size={18} aria-hidden="true" /></span><h2 id="glance-title">At a glance</h2></div>
                <div id="care" className="takeaway"><h3>Current care</h3><div>
                  {brief.care ? <>
                    <p>{brief.care.text}</p>
                    {citation(brief.care.citationId, "View guideline evidence")}
                  </> : <Notice tone={brief.careStatus === "unavailable" ? "error" : "neutral"}>
                    <strong>{brief.careStatus === "insufficient_evidence" ? "Insufficient guideline evidence" : "Current care unavailable"}</strong>
                    <p>{brief.careNote ?? "Guideline evidence is unavailable for this run."}</p>
                  </Notice>}
                  {brief.care && <p className="supporting gap-note">{brief.careNote ?? "The guideline covers selected topics."} Local treatment patterns are outside scope.</p>}
                  {brief.additionalCare && brief.additionalCare.length > 0 && <details className="care-details">
                    <summary>More guideline findings</summary>
                    {brief.additionalCare.map(claim => <div key={claim.citationId}>
                      <p>{claim.text}</p>{citation(claim.citationId, "View guideline evidence")}
                    </div>)}
                  </details>}
                </div></div>
                <div className="takeaway"><h3>Treatments in development</h3><div>
                  {watch ? <><p><strong>What to watch</strong> · {watch.name} is listed in a Phase {trialPhases(watch).join(" / ")} study with no results posted.</p>
                    {citation(watch.id, watch.id, "record")}</> :
                    <p>{available ? "See the trial section for the current shortlist and filters." : "Trial evidence is unavailable in this run."}</p>}
                </div></div>
                <div className="takeaway"><h3>Organizations involved</h3><div>
                  <p>{organizations.length ? organizations[0].name + " is a documented " + organizations[0].roles[0].role.toLowerCase() + " in the current shortlist." : "There are no organization roles linked to the trial rows shown."}</p>
                  {organizations.length > 0 && citation(organizations[0].roles[0].trialId, organizations[0].roles[0].trialId, "record")}
                </div></div>
              </section>

              <form className="surface follow-up" onSubmit={submitFollowUp}>
                <label htmlFor="follow-up">Ask a follow-up</label>
                <div className="follow-up-input">
                  <input id="follow-up" value={followUp} maxLength={180} onChange={event => setFollowUp(event.target.value)} placeholder="Show only phase 3 trials" />
                  <button type="submit" className="button primary" disabled={pending}>Send <ArrowRight size={16} aria-hidden="true" /></button>
                </div>
                <div className="input-presets" role="group" aria-label="Demo follow-up presets">
                  <span className="supporting">Quick fill</span>
                  <button className="chip" type="button" disabled={pending} onClick={() => {
                    setFollowUp("Show only phase 3 trials");
                    setFeedback("");
                  }}>Show only phase 3 trials</button>
                </div>
                {feedback && <p className="supporting" role="status">{feedback}</p>}
              </form>

              <section id="pipeline" className="surface detail-section">
                <div className="section-heading"><span className="icon-tile"><FlaskConical size={18} aria-hidden="true" /></span><div>
                  <h2>Treatments in development</h2><p className="supporting">Trial search scope · {brief.trialScope ?? "Includes international studies"}</p>
                </div></div>
                {registryNeedsRetry ? <Notice tone="error">
                  <strong>{brief.registry === "partial" ? "Trial results are incomplete." : "Live trial evidence is unavailable."}</strong>
                  {failedPhases && <p>The {failedPhases} {failedPhases.includes(" and ") ? "searches couldn’t complete." : "search couldn’t complete."}</p>}
                  {brief.registry === "partial" && <p>Showing studies returned by the completed search.</p>}
                  {snapshotVisible && <p>Showing saved records from {displayDate(brief.snapshotDate)}.</p>}
                  {!notice && <button type="button" className="button secondary" disabled={pending} onClick={retryBriefing}>{retryLabel}</button>}
                </Notice> : snapshotVisible && <p className="supporting">Saved records from {displayDate(brief.snapshotDate)}.</p>}

                <div className="filters">
                  <label htmlFor="trial-phase">Phase<select id="trial-phase" ref={phaseSelect} value={phase} onChange={event => changeFilters(event.target.value, status)}>
                    <option value="">All phases</option>{["1", "2", "3", "4"].map(value => <option key={value} value={value}>Phase {value}</option>)}
                  </select></label>
                  <label htmlFor="registry-status">Registry status<select id="registry-status" value={status} onChange={event => changeFilters(phase, event.target.value)}>
                    <option value="">All statuses</option>{[...new Set(brief.trials.map(trial => trial.status).filter(Boolean))].map(value => <option key={value}>{value}</option>)}
                  </select></label>
                  {available && <span className="supporting" role="status">Matching studies in shortlist {trials.length}</span>}
                </div>
                {(phase || status) && <div className="filters">
                  {phase && <button type="button" className="chip" aria-label="Clear phase filter" onClick={() => { changeFilters("", status); phaseSelect.current?.focus(); }}>Phase {phase} <X size={13} aria-hidden="true" /></button>}
                  {status && <button type="button" className="chip" aria-label="Clear registry status filter" onClick={() => { changeFilters(phase, ""); phaseSelect.current?.focus(); }}>{status} <X size={13} aria-hidden="true" /></button>}
                </div>}
                {available && !trials.length && <Notice><strong>{brief.registry === "partial" ? "No matching studies in the available results." : "No matching trials."}</strong>
                  <p>{brief.registry === "empty" ? "The simulated registry search completed with zero records." : brief.registry === "no_matches" ? "The live search returned no eligible studies for the shortlist." : "No study in the shortlist matches these filters."}</p>
                </Notice>}
                {trials.length > 0 && <>
                  <p className="supporting table-hint" id="table-hint">Scroll the trial table to see all columns.</p>
                  <div className="table-scroll" role="region" aria-label="Trial comparison" aria-describedby="table-hint" tabIndex={0}>
                    <table>
                      <thead><tr>{["Intervention and population", "Phase", "Registry status", "Last update", "Study record", "U.S. approval"].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
                      <tbody>{trials.map(trial => <tr key={trial.id}>
                        <th scope="row">{trial.name}<span className="supporting">{trial.population || "Unknown"}</span></th>
                        <td>{trialPhases(trial).join(" / ") || "Unknown"}</td>
                        <td><span className="status">{trial.status || "Unknown"}</span></td>
                        <td>{trial.date ? <time dateTime={trial.date}>{displayDate(trial.date)}</time> : "Unknown"}</td>
                        <td>{citation(trial.id, trial.id, "record")}</td>
                        <td>{trial.approvalId && brief.evidence[trial.approvalId] ? citation(trial.approvalId, "Approved · FDA") : "Unverified"}</td>
                      </tr>)}</tbody>
                    </table>
                  </div>
                  <p className="supporting">Registry status describes the study. Approval applies to the indication in the linked U.S. label.</p>
                </>}
              </section>

              {brief.approval && <section className="surface detail-section" aria-labelledby="regulatory-heading">
                <div className="section-heading"><span className="icon-tile"><BookOpen size={18} aria-hidden="true" /></span><h2 id="regulatory-heading">U.S. regulatory evidence</h2></div>
                <p>{brief.approval.text}</p>
                {citation(brief.approval.citationId, "View FDA evidence")}
              </section>}

              <section id="organizations" className="surface detail-section">
                <div className="section-heading"><span className="icon-tile"><Building2 size={18} aria-hidden="true" /></span><div>
                  <h2>Organizations involved</h2><p className="supporting">Documented roles for the studies shown above.</p>
                </div></div>
                {organizations.length ? <ul className="organization-list">{organizations.map(org => <li key={org.name}>
                  <h3>{org.name}</h3>{org.roles.map(({ role, trialId }) => <p key={role + trialId}>{role} {citation(trialId, trialId, "record")}</p>)}
                </li>)}</ul> : <p className="supporting">{available ? "No organization roles are available for the studies shown." : "Organization roles are unavailable because live trial evidence couldn’t be retrieved."}</p>}
              </section>

              {brief.burden && brief.burden.status !== "not_requested" && <section className="surface detail-section">
                <h2>Community burden</h2>
                {brief.burden.status === "available" && brief.burden.evidence ? <>
                  <p>{brief.burden.location} · {brief.burden.year} modeled adult asthma prevalence: {brief.burden.prevalence}% (95% CI {brief.burden.lower95}–{brief.burden.upper95}%).</p>
                  {citation(brief.burden.evidence.id, "View CDC evidence")}
                </> : <Notice tone={brief.burden.status === "unavailable" ? "error" : "neutral"}>
                  <strong>{brief.burden.status === "unavailable" ? "County estimate unavailable" : "No county estimate published"}</strong>
                  <p>{brief.burden.reason}</p>
                </Notice>}
              </section>}

              <details className="surface activity" id="research-activity" ref={researchActivity}>
                <summary><BookOpen size={17} aria-hidden="true" /> View research activity</summary>
                <dl className="evidence-fields">
                  <div><dt>Source</dt><dd>ClinicalTrials.gov</dd></div>
                  <div><dt>Evidence mode</dt><dd>{snapshotVisible ? "Saved records" : brief.registry === "outage" && brief.activity ? "Registry unavailable" : brief.registry === "partial" ? "Partial live search" : brief.activity ? "Live search" : "Simulated registry response"}</dd></div>
                  <div><dt>Briefing scope</dt><dd>Asthma · Adults · International trial records</dd></div>
                  {brief.activity && <>
                    <div><dt>Tool</dt><dd>{brief.activity.tool}</dd></div>
                    <div><dt>Tool selection</dt><dd>{brief.activity.selection === "model" ? "Selected by the model" : "Application default"}</dd></div>
                    <div><dt>Validated arguments</dt><dd>{brief.activity.arguments.condition} · {brief.activity.arguments.population}</dd></div>
                    <div><dt>Registry processing time</dt><dd>{brief.activity.registryProcessedAt ?? "Unavailable"}</dd></div>
                  </>}
                  <div><dt>Result</dt><dd>{available ? brief.trials.length + " shortlist records" + (brief.activity ? " from " + brief.activity.candidates + " candidates" : "") : "Registry unavailable"}</dd></div>
                </dl>
                {outcomes && Object.keys(outcomes).length > 0 && <>
                  <h3 className="activity-heading">Research calls</h3>
                  <dl className="evidence-fields">
                    {researchOperations.map(operation => {
                      const outcome = outcomes[operation];
                      if (!outcome) return null;
                      return <div key={operation}>
                        <dt>{researchLabels[operation]}</dt>
                        <dd className={outcome === "failed" ? "call-failed" : undefined}>{researchResult(operation, outcome)}</dd>
                      </div>;
                    })}
                    <div><dt>FDA · Regulatory evidence</dt><dd>Reviewed record used</dd></div>
                  </dl>
                </>}
                <div className="activity-records">{brief.trials.map(trial => <span key={trial.id}>{citation(trial.id, trial.id, "record")}</span>)}</div>
              </details>
            </div>
            {selected && <EvidencePanel source={selected} claim={[brief.care, ...(brief.additionalCare ?? []), ...(brief.approval ? [brief.approval] : [])].find(claim => claim?.citationId === selected.id)?.text} onClose={closeEvidence} />}
          </div>
        </>}
      </main>
    </>
  );
}

function Notice({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "error" }) {
  return <div className={"notice " + tone} role="status"><CircleAlert size={18} aria-hidden="true" /><div>{children}</div></div>;
}
