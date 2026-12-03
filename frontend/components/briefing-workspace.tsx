"use client";

import { useEffect, useRef, useState, useTransition, type FormEvent, type MouseEvent, type ReactNode } from "react";
import { ArrowRight, BookOpen, Building2, CircleAlert, FileText, FlaskConical, Layers3, Search, X } from "lucide-react";
import { findCondition, generateAdultAsthmaBrief, readBriefing, startBriefing } from "../app/actions";
import { asthmaScope, displayDate, isPersonalRequest, organizationsFor, readFollowUp, trialPhases, type Brief, type ConditionOption, type ConditionScope, type Scenario } from "../lib/briefing";
import { EvidencePanel } from "./evidence-panel";

type EntryNotice = "unresolved" | "empty" | "error" | "catalog_error" | null;
type LoadOptions = { scope?: ConditionScope; refresh?: boolean; resumeId?: string };

const scenarios: { value: Scenario; label: string }[] = [
  { value: "saved", label: "Saved records" },
  { value: "empty", label: "Successful search with zero results" },
  { value: "outage", label: "Registry outage without saved records" },
  { value: "fallback", label: "Registry outage with saved records" },
  { value: "error", label: "Brief request fails" },
];

const quickFillGroups = [
  { label: "Guidelines and trials", conditions: ["Asthma", "COPD", "HFpEF", "Type 2 diabetes", "Chronic kidney disease"] },
  { label: "Trial evidence", conditions: ["HFrEF", "IPF", "Obesity", "Atrial fibrillation", "Rheumatoid arthritis", "Migraine"] },
];

export function BriefingWorkspace({ showScenarios }: { showScenarios: boolean }) {
  const [brief, setBrief] = useState<Brief | null>(null);
  const [condition, setCondition] = useState("");
  const [options, setOptions] = useState<ConditionOption[]>([]);
  const [confirmedScope, setConfirmedScope] = useState<ConditionScope | null>(null);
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

  function resetFilters() {
    setPhase("");
    setStatus("");
    setFeedback("");
  }

  function startOver() {
    setBrief(null);
    setCondition("");
    setOptions([]);
    setConfirmedScope(null);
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

  function load(next: Scenario, { scope, refresh, resumeId }: LoadOptions = {}) {
    setNotice(null);
    setRedirect(false);
    startTransition(async () => {
      try {
        let result: Brief | null;
        if (showScenarios) {
          result = await generateAdultAsthmaBrief(next);
        } else {
          let run;
          if (resumeId) {
            setRunStage("Checking briefing status…");
            run = await readBriefing(resumeId);
          } else {
            let target = scope ?? confirmedScope;
            if (!target) {
              setRunStage("Checking condition coverage…");
              const resolution = await findCondition(condition.trim());
              if (resolution.status !== "matched") {
                setOptions(resolution.options);
                if (resolution.status === "unresolved") setNotice("unresolved");
                return;
              }
              target = resolution.options[0].scope;
            }
            setConfirmedScope(target);
            setOptions([]);
            setRunStage("Queueing briefing…");
            run = await startBriefing(target, countyFips);
          }
          setResumeRun(run.id);
          const deadline = Date.now() + 120_000;
          while (run.status === "queued" || run.status === "running") {
            setRunStage(run.status === "queued" ? "Briefing queued…" : "Gathering guidelines and live trial records…");
            if (Date.now() >= deadline) throw new Error("Briefing still pending");
            await new Promise(resolve => setTimeout(resolve, 750));
            run = await readBriefing(run.id);
          }
          setResumeRun(null);
          result = run.brief;
        }
        if (!result) {
          setNotice("error");
          return;
        }
        setCondition("");
        focusAfterRequest.current = !refresh;
        if (refresh && selected && !result.evidence[selected.id]) setSelectedId(null);
        setBrief(result);
        if (refresh && status && !result.trials.some(trial => trial.status === status)) setStatus("");
        if (refresh) requestAnimationFrame(() => phaseSelect.current?.focus());
      } catch {
        setNotice("error");
      } finally {
        setRunStage("");
      }
    });
  }

  function submitCondition(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = condition.trim();
    if (isPersonalRequest(value)) {
      setOptions([]);
      setConfirmedScope(null);
      setCondition("");
      setNotice(null);
      setRedirect(true);
    } else if (!value) {
      setNotice("empty");
    } else if (showScenarios && !/^(adult )?asthma$/i.test(value)) {
      setNotice("unresolved");
    } else {
      load(scenario);
    }
  }

  function fillDemoInput(value = "Asthma", fips = "") {
    setCondition(value);
    setConfirmedScope(null);
    setOptions([]);
    setCountyFips(fips);
    setNotice(null);
    setResumeRun(null);
    setRedirect(false);
  }

  function browseConditions() {
    setNotice(null);
    setRedirect(false);
    setRunStage("Loading condition list…");
    startTransition(async () => {
      try {
        const catalog = await findCondition("");
        setOptions(catalog.options);
      } catch {
        setNotice("catalog_error");
      } finally {
        setRunStage("");
      }
    });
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
      case "phase": changeFilters(result.phase, status); setFeedback("Phase " + result.phase + " applied to " + (brief?.scope.condition ?? "the shortlist") + "."); break;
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
              <input id="condition" ref={entryField} value={condition} maxLength={180} placeholder={showScenarios ? "e.g. Asthma" : "e.g. COPD, type 2 diabetes, or migraine"} disabled={pending}
                onChange={event => { setCondition(event.target.value); setOptions([]); setConfirmedScope(null); setNotice(null); setResumeRun(null); }} />
            </div>
            {!showScenarios && <>
              <label htmlFor="county-fips">County FIPS code (optional)</label>
              <div className="entry-input">
                <input id="county-fips" inputMode="numeric" pattern="[0-9]{5}" maxLength={5} placeholder="e.g. 26163" disabled={pending}
                  value={countyFips} onChange={event => { setCountyFips(event.target.value); setNotice(null); setResumeRun(null); }} />
              </div>
            </>}
            <fieldset className="quick-fill">
              <legend>Quick fill</legend>
              {showScenarios ? <button className="chip" type="button" disabled={pending} onClick={() => fillDemoInput()}>Asthma</button>
                : <>
                  {quickFillGroups.map(group => <div className="input-presets" role="group" aria-label={group.label} key={group.label}>
                    <span className="supporting">{group.label}</span>
                    {group.conditions.map(name => <button className="chip" type="button" disabled={pending} key={name}
                      onClick={() => fillDemoInput(name)}>{name}</button>)}
                  </div>)}
                  <div className="input-presets" role="group" aria-label="County examples">
                    <span className="supporting">County examples</span>
                    {["Asthma", "COPD"].map(name => <button className="chip" type="button" disabled={pending} key={name}
                      onClick={() => fillDemoInput(name, "26163")}>{name} + Wayne County</button>)}
                  </div>
                </>}
            </fieldset>
            <button className="button primary" type="submit" disabled={pending}>Generate brief <ArrowRight size={17} aria-hidden="true" /></button>
            {!showScenarios && <button className="button secondary" type="button" disabled={pending}
              onClick={browseConditions}>Browse supported conditions</button>}
            <p className="supporting">{showScenarios
              ? <>Simulated recovery scenarios use the adult asthma packet. <a href="/">Open live condition briefings</a> to use another condition.</>
              : "Adult U.S. briefings. Guideline and FDA coverage varies by condition."}</p>
          </form>
          {pending && <p role="status">{runStage || "Gathering guidelines and trial records…"}</p>}
          {notice === "empty" && <Notice>Enter a condition to start a briefing.</Notice>}
          {notice === "unresolved" && <Notice>{showScenarios
            ? "The simulated scenarios support adult asthma."
            : "We couldn’t match that condition. Try a specific diagnosis or browse supported conditions."}</Notice>}
          {notice === "catalog_error" && <Notice tone="error">The condition list couldn’t load. Try Browse supported conditions again.</Notice>}
          {options.length > 0 && <section className="condition-options" aria-labelledby="condition-options-heading">
            <h2 id="condition-options-heading">Choose a condition</h2>
            <p className="supporting">Confirm which condition you want the brief to cover.</p>
            {options.map(option => <button className="button secondary condition-choice" key={option.scope.conditionId}
              type="button" disabled={pending} onClick={() => {
                setCondition(option.scope.condition);
                load(scenario, { scope: option.scope });
              }}>
              <span>{option.scope.condition}</span>
              <span className="supporting">{option.coverage === "pilot" ? "Guideline and FDA evidence" : "Trial evidence only"}</span>
            </button>)}
          </section>}
          {notice === "error" && <Notice tone="error">The brief couldn’t load.
            <button type="button" className="button secondary" disabled={pending} onClick={() => load(scenario, { resumeId: resumeRun ?? undefined })}>{resumeRun ? "Check briefing status" : "Try again"}</button>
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
            else load("saved", { scope: asthmaScope });
          }}>{brief ? "Return to the population briefing" : "View adult asthma overview"}</button>
        </section>}

        {brief && <>
          <header className="brief-heading">
            <div className="heading-row">
              <div><p className="eyebrow">Condition briefing</p><h1 ref={title} tabIndex={-1}>{brief.scope.condition}</h1></div>
              <button className="button secondary" type="button" onClick={startOver} disabled={pending}>Start new briefing</button>
            </div>
            <dl className="scope">
              <div><dt>Population</dt><dd>{brief.scope.population}</dd></div>
              <div><dt>Care and approvals</dt><dd>United States</dd></div>
              <div><dt>Briefing date</dt><dd><time dateTime={brief.generatedAt}>{displayDate(brief.generatedAt)}</time></dd></div>
            </dl>
            {brief.scope.conditionId !== "asthma" && brief.scope.evidencePackVersion && <p className="supporting">
              Local pilot · Independent clinical review pending
            </p>}
            <nav className="section-nav" aria-label="Briefing sections">
              <a href="#care">Current care</a><a href="#pipeline">Treatments in development</a><a href="#organizations">Organizations involved</a>
            </nav>
          </header>

          <div className={"workspace" + (selected ? " inspecting" : "")}>
            <div className="brief-content">
              <section className="surface glance" aria-labelledby="glance-title">
                <div className="section-heading"><span className="icon-tile"><FileText size={18} aria-hidden="true" /></span><h2 id="glance-title">At a glance</h2></div>
                <div id="care" className="takeaway"><h3>Current care</h3><div>
                  {brief.care ? <>
                    <p>{brief.care.text}</p>
                    {citation(brief.care.citationId, "View guideline evidence")}
                  </> : <Notice>{brief.careNote ?? "Guideline evidence is unavailable for this run."}</Notice>}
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
                {brief.registry === "outage" || brief.registry === "fallback" ? <Notice tone="error">
                  <strong>The trial registry is unavailable.</strong>
                  {snapshotVisible && <p>Showing saved records from {displayDate(brief.snapshotDate)}.</p>}
                  <button type="button" className="button secondary" disabled={pending} onClick={() => load("saved", { refresh: true, scope: brief.scope, resumeId: resumeRun ?? undefined })}>{pending ? runStage || "Retrying…" : resumeRun ? "Check briefing status" : "Retry trial search"}</button>
                </Notice> : snapshotVisible && <p className="supporting">Saved records from {displayDate(brief.snapshotDate)}.</p>}
                {notice === "error" && <Notice tone="error">The trial shortlist couldn’t reload. Retry the search to try again.</Notice>}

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
                {available && !trials.length && <Notice><strong>No matching trials.</strong>
                  <p>{brief.registry === "empty" ? "The simulated registry search completed with zero records." : brief.registry === "no_matches" ? "The live search returned no eligible studies for the shortlist." : "No study in the shortlist matches these filters."}</p>
                </Notice>}
                {trials.length > 0 && <>
                  <p className="supporting table-hint" id="table-hint">Scroll the trial table to see all columns.</p>
                  <div className="table-scroll" role="region" aria-label="Trial comparison" aria-describedby="table-hint" tabIndex={0}>
                    <table>
                      <thead><tr>{["Intervention and population", "Phase", "Registry status", "Last update", "Study record", "U.S. approval"].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
                      <tbody>{trials.map(trial => <tr key={trial.id}>
                        <th scope="row">{trial.name}<span className="supporting">{trial.population || "Unknown"}</span></th>
                        <td>{trialPhases(trial).join(" / ") || (trial.phaseNotApplicable ? "Not applicable" : "Unknown")}</td>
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

              <section className="surface detail-section" aria-labelledby="regulatory-heading">
                <div className="section-heading"><span className="icon-tile"><BookOpen size={18} aria-hidden="true" /></span><h2 id="regulatory-heading">U.S. regulatory evidence</h2></div>
                {brief.approval ? <>
                  <p>{brief.approval.text}</p>
                  {citation(brief.approval.citationId, "View FDA evidence")}
                </> : <Notice>Approval has not been verified for this condition and population.</Notice>}
              </section>

              <section id="organizations" className="surface detail-section">
                <div className="section-heading"><span className="icon-tile"><Building2 size={18} aria-hidden="true" /></span><div>
                  <h2>Organizations involved</h2><p className="supporting">Documented roles for the studies shown above.</p>
                </div></div>
                {organizations.length ? <ul className="organization-list">{organizations.map(org => <li key={org.name}>
                  <h3>{org.name}</h3>{org.roles.map(({ role, trialId }) => <p key={role + trialId}>{role} {citation(trialId, trialId, "record")}</p>)}
                </li>)}</ul> : <p className="supporting">No organization roles are available for the studies shown.</p>}
              </section>

              {brief.burden && brief.burden.status !== "not_requested" && <section className="surface detail-section">
                <h2>Community burden</h2>
                {brief.burden.status === "available" && brief.burden.evidence ? <>
                  <p>{brief.burden.location} · {brief.burden.year} · {brief.burden.evidence.title}: {brief.burden.prevalence}% modeled prevalence (95% CI {brief.burden.lower95}–{brief.burden.upper95}%).</p>
                  {citation(brief.burden.evidence.id, "View CDC evidence")}
                </> : <Notice>{brief.burden.reason}</Notice>}
              </section>}

              <details className="surface activity">
                <summary><BookOpen size={17} aria-hidden="true" /> View research activity</summary>
                <dl className="evidence-fields">
                  <div><dt>Source</dt><dd>ClinicalTrials.gov</dd></div>
                  <div><dt>Evidence mode</dt><dd>{snapshotVisible ? "Saved records" : brief.registry === "outage" && brief.activity ? "Registry unavailable" : brief.activity ? "Live search" : "Simulated registry response"}</dd></div>
                  <div><dt>Briefing scope</dt><dd>{brief.scope.condition} · {brief.scope.population} · International trial records</dd></div>
                  {brief.activity && <>
                    <div><dt>Tool</dt><dd>{brief.activity.tool}</dd></div>
                    <div><dt>Tool selection</dt><dd>{brief.activity.selection === "model" ? "Selected by the model" : "Application default"}</dd></div>
                    <div><dt>Validated arguments</dt><dd>{brief.activity.arguments.condition} · {brief.activity.arguments.population}</dd></div>
                    <div><dt>Registry processing time</dt><dd>{brief.activity.registryProcessedAt ?? "Unavailable"}</dd></div>
                  </>}
                  <div><dt>Result</dt><dd>{available ? brief.trials.length + " shortlist records" + (brief.activity ? " from " + brief.activity.candidates + " candidates" : "") : "Registry unavailable"}</dd></div>
                </dl>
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
