"use client";

import { useEffect, useRef, useState, type FormEvent, type MouseEvent, type ReactNode } from "react";
import { ArrowRight, BookOpen, Building2, CalendarDays, ChevronDown, ChevronRight, CircleAlert, FileText, FlaskConical, Globe2, MapPin, MessageSquare, Plus, Search, ShieldCheck, Users, X } from "lucide-react";
import { generateAdultAsthmaBrief } from "../app/actions";
import { BriefingRequestError, findCondition, readBriefing, startBriefing } from "../lib/briefing-client";
import { asthmaScope, displayDate, displayTimestamp, isPersonalRequest, isRegistryLookup, organizationsFor, readFollowUp, researchOperations, trialPhases, type Brief, type ConditionOption, type ConditionScope, type PackProvider, type ResearchOperation, type ResearchOutcome, type Scenario, type SourceCall } from "../lib/briefing";
import { BriefingMark, BriefingProgress, RunAnnouncement, RunFeedback, type RunActivity, type RunProblem } from "./briefing-progress";
import { EvidencePanel } from "./evidence-panel";

type EntryNotice = "unresolved" | "catalog_error" | "empty" | null;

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

const researchLabels: Record<ResearchOperation, string> = {
  queryEmbedding: "Previous run · Guideline embedding",
  guidelineSearch: "Previous run · Guideline lookup",
  toolSelection: "Ollama · Trial tool selection",
  phase3Search: "ClinicalTrials.gov · Phase 3 search",
  phase2Search: "ClinicalTrials.gov · Phase 2 search",
  unphasedSearch: "ClinicalTrials.gov · Studies without a phase",
  conditionSearch: "ClinicalTrials.gov · All-phase condition search",
  registryVersion: "ClinicalTrials.gov · Processing timestamp",
  countyEstimate: "CDC PLACES · County estimate",
  healthTopics: "MedlinePlus · Health topics",
  practiceLiterature: "PubMed · Guidelines and reviews",
  drugLabels: "openFDA · Drug labels",
};

const emptyResults: Record<ResearchOperation, string> = {
  queryEmbedding: "No embedding returned",
  guidelineSearch: "No usable guideline passages",
  toolSelection: "No tool call returned",
  phase3Search: "No eligible studies",
  phase2Search: "No eligible studies",
  unphasedSearch: "No eligible studies",
  conditionSearch: "No eligible studies",
  registryVersion: "No timestamp returned",
  countyEstimate: "No estimate published",
  healthTopics: "No matching health topic",
  practiceLiterature: "No matching guidelines or reviews",
  drugLabels: "No matching drug labels",
};

const packSections = [
  { provider: "healthTopics", heading: "Condition overview", publisher: "MedlinePlus" },
  { provider: "practiceLiterature", heading: "Guidelines and reviews", publisher: "PubMed" },
  { provider: "drugLabels", heading: "Drug label references", publisher: "openFDA" },
] as const satisfies readonly { provider: PackProvider; heading: string; publisher: string }[];

function researchResult(operation: ResearchOperation, outcome: ResearchOutcome) {
  if (outcome === "empty") return emptyResults[operation];
  if (outcome === "skipped") {
    if (operation === "countyEstimate") return "County estimate not requested";
    if (operation === "guidelineSearch") return "Guideline search did not run";
    if (operation === "toolSelection") return "Used the confirmed condition directly";
    return "Call did not run";
  }
  return outcome === "failed" ? "Couldn’t complete" : "Completed";
}

export function BriefingWorkspace({ showScenarios, hostedDemo }: { showScenarios: boolean; hostedDemo: boolean }) {
  const [brief, setBrief] = useState<Brief | null>(null);
  const [condition, setCondition] = useState("");
  const [options, setOptions] = useState<ConditionOption[]>([]);
  const [catalogPending, setCatalogPending] = useState(false);
  const [activeCondition, setActiveCondition] = useState<string | null>(null);
  const [countyFips, setCountyFips] = useState("");
  const [followUp, setFollowUp] = useState("");
  const [phase, setPhase] = useState("");
  const [status, setStatus] = useState("");
  const [notice, setNotice] = useState<EntryNotice>(null);
  const [redirect, setRedirect] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [scenario, setScenario] = useState<Scenario>("saved");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [activity, setActivity] = useState<RunActivity | null>(null);
  const [estimatedSeconds, setEstimatedSeconds] = useState<number | null>(null);
  const [runProblem, setRunProblem] = useState<RunProblem | null>(null);
  const request = useRef<{ id: string; accepted: boolean; scope: ConditionScope } | null>(null);
  const loading = useRef(false);
  const origin = useRef<HTMLButtonElement>(null);
  const researchActivity = useRef<HTMLDetailsElement>(null);
  const entryField = useRef<HTMLInputElement>(null);
  const entrySubmit = useRef<HTMLButtonElement>(null);
  const progressHeading = useRef<HTMLHeadingElement>(null);
  const phaseSelect = useRef<HTMLSelectElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const redirectHeading = useRef<HTMLHeadingElement>(null);
  const focusAfterRequest = useRef(false);
  const pending = activity !== null;
  const needsStatusCheck = runProblem === "status" || runProblem === "waiting";

  useEffect(() => {
    if (brief && focusAfterRequest.current) {
      focusAfterRequest.current = false;
      title.current?.focus();
    }
  }, [brief]);

  useEffect(() => {
    if (redirect) redirectHeading.current?.focus();
  }, [redirect]);

  useEffect(() => {
    if (pending) progressHeading.current?.focus();
    else if (runProblem) entrySubmit.current?.focus();
  }, [pending, runProblem]);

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
  const sourceCalls = brief?.activity?.calls ?? [];
  const collectedPack = brief?.collectedPack;
  const healthTopic = collectedPack?.sources.healthTopics.citationIds[0];
  const literature = collectedPack?.sources.practiceLiterature.citationIds.length;
  const hasCallIssue = Object.values(outcomes ?? {}).includes("failed") || outcomes?.queryEmbedding === "empty";
  const failedPhases = ([
    ["phase3Search", "Phase 3"], ["phase2Search", "Phase 2"], ["unphasedSearch", "studies without a phase"],
    ["conditionSearch", "condition"],
  ] as const).filter(([operation]) => outcomes?.[operation] === "failed").map(([, label]) => label).join(" and ");

  function resetFilters() {
    setPhase("");
    setStatus("");
    setFeedback("");
  }

  function startOver() {
    if (loading.current) return;
    setBrief(null);
    setOptions([]);
    setActiveCondition(null);
    setCondition("");
    setCountyFips("");
    setFollowUp("");
    setSelectedId(null);
    setRedirect(false);
    setNotice(null);
    setScenario("saved");
    clearRun();
    resetFilters();
    requestAnimationFrame(() => entryField.current?.focus());
  }

  function clearRun() {
    request.current = null;
    setRunProblem(null);
  }

  async function load(next: Scenario, refineExisting = false, scope?: ConditionScope) {
    if (loading.current || catalogPending) return;
    loading.current = true;
    setNotice(null);
    setRedirect(false);
    setRunProblem(null);
    setActiveCondition(scope?.condition ?? request.current?.scope.condition ?? (showScenarios ? asthmaScope.condition : null));
    setActivity(showScenarios ? "demo" : request.current?.accepted ? "checking" : "starting");
    try {
      let result: Brief | null;
      if (showScenarios) {
        result = await generateAdultAsthmaBrief(next);
      } else {
        if (!request.current) {
          let target = scope;
          if (!target) {
            const resolution = await findCondition(condition.trim());
            if (resolution.options.length !== 1) {
              setOptions(resolution.options);
              if (resolution.status === "unresolved") setNotice("unresolved");
              return;
            }
            target = resolution.options[0].scope;
          }
          request.current = { id: crypto.randomUUID(), accepted: false, scope: target };
        }
        setOptions([]);
        const submission = request.current;
        setActiveCondition(submission.scope.condition);
        let run = submission.accepted ? await readBriefing(submission.id)
          : await startBriefing(submission.scope, submission.id, countyFips);
        submission.id = run.id;
        submission.accepted = true;
        const deadline = Date.now() + 120_000;
        while (run.status === "queued" || run.status === "running") {
          if (Date.now() >= deadline) {
            setRunProblem("waiting");
            return;
          }
          setActivity(run.status === "queued" ? "queued" : run.stage ?? "working");
          setEstimatedSeconds(run.estimatedSecondsRemaining);
          await new Promise(resolve => setTimeout(resolve, 750));
          run = await readBriefing(submission.id);
        }
        request.current = null;
        result = run.brief;
      }
      if (!result) {
        setRunProblem("failed");
        return;
      }
      setCondition("");
      focusAfterRequest.current = !refineExisting;
      if (refineExisting && selected && !result.evidence[selected.id]) setSelectedId(null);
      setBrief(result);
      if (refineExisting && status && !result.trials.some(trial => trial.status === status)) setStatus("");
      if (refineExisting) requestAnimationFrame(() => phaseSelect.current?.focus());
    } catch (error) {
      if (error instanceof BriefingRequestError && error.status === 429) {
        setRunProblem("capacity");
      } else {
        setRunProblem(showScenarios ? "failed" : request.current?.accepted ? "status" : "submit");
      }
    } finally {
      setEstimatedSeconds(null);
      setActivity(null);
      loading.current = false;
    }
  }

  function retryBriefing() {
    void load("saved", true, brief?.scope);
  }

  const retryLabel = pending ? "Refreshing briefing…" : needsStatusCheck ? "Check briefing status" : "Refresh briefing";

  function submitCondition(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (loading.current || catalogPending) return;
    if (runProblem && (condition.trim() || request.current || showScenarios)) {
      load(scenario);
      return;
    }
    const value = condition.trim();
    if (isPersonalRequest(value)) {
      setCondition("");
      setNotice(null);
      setRedirect(true);
    } else if (!value) {
      setNotice("empty");
    } else if (showScenarios && !/^(adult )?asthma$/i.test(value)) {
      setNotice("unresolved");
    } else {
      void load(scenario);
    }
  }

  function fillDemoInput(value = "Asthma", fips = "") {
    setCondition(value);
    setOptions([]);
    setCountyFips(fips);
    setNotice(null);
    clearRun();
    setRedirect(false);
  }

  async function browseConditions() {
    if (loading.current || catalogPending) return;
    setNotice(null);
    setRedirect(false);
    clearRun();
    setCatalogPending(true);
    try {
      setOptions((await findCondition("")).options);
    } catch {
      setNotice("catalog_error");
    } finally {
      setCatalogPending(false);
    }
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
    setFeedback("");
    switch (result.kind) {
      case "redirect": setRedirect(true); break;
      case "clear": changeFilters("", ""); setFeedback("Trial filters cleared."); break;
      case "phase": changeFilters(result.phase, status); setFeedback(`Phase ${result.phase} applied to ${brief?.scope.condition ?? "the shortlist"}.`); break;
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
        <a href="/" className="brand"><BriefingMark compact />Scopeleaf</a>
        <p className="app-context"><span>Fictional client</span><strong>Alder Reach Health</strong></p>
      </div></header>
      <main className="container main">
        {!brief && <section className="entry surface">
          <RunAnnouncement activity={activity} estimatedSeconds={estimatedSeconds} problem={runProblem} />
          {activity && <BriefingProgress activity={activity} estimatedSeconds={estimatedSeconds} condition={activeCondition} countyFips={countyFips} headingRef={progressHeading} />}
          <div className="intake-layout entry-editor" hidden={pending}>
            <div className="intake-intro">
              <BriefingMark />
              <h1>Build a condition briefing</h1>
              <p className="entry-description">Review current care, studies in development, and the organizations involved before your service-line discussion.</p>
              <div className="progress-scope"><strong>Briefing scope</strong><span>{showScenarios ? "Adult asthma" : "Adults 18+"} · U.S. care and approvals</span></div>
            </div>
            <div className="entry-detail">
              <h2>Briefing details</h2>
              <form className="entry-form" onSubmit={submitCondition}>
                <label htmlFor="condition">Condition</label>
                <div className="entry-input">
                  <Search size={19} aria-hidden="true" />
                  <input id="condition" ref={entryField} value={condition} maxLength={180} placeholder={showScenarios ? "e.g. Asthma" : "e.g. asthma or sickle cell disease"} disabled={pending || catalogPending}
                    aria-describedby={showScenarios ? undefined : "condition-hint"}
                    onChange={event => { setCondition(event.target.value); setOptions([]); setNotice(null); clearRun(); }} />
                </div>
                {!showScenarios && <p id="condition-hint" className="supporting">Enter a condition name without patient details.</p>}
                {!showScenarios && <>
                  <label htmlFor="county-fips">County FIPS code (optional)</label>
                  <div className="entry-input">
                    <MapPin size={18} aria-hidden="true" />
                    <input id="county-fips" inputMode="numeric" pattern="[0-9]{5}" maxLength={5} placeholder="e.g. 26163" disabled={pending}
                      value={countyFips} onChange={event => { setCountyFips(event.target.value); setNotice(null); clearRun(); }} />
                  </div>
                </>}
                <fieldset className="quick-fill">
                  <legend>Quick fill</legend>
                  {showScenarios ? <button className="chip" type="button" disabled={pending || catalogPending} onClick={() => fillDemoInput()}>Asthma</button>
                    : <>
                      {hostedDemo
                        ? ["Asthma", "COPD", "Sickle cell disease"].map(name => <button className="chip" type="button"
                          disabled={pending || catalogPending} key={name} onClick={() => fillDemoInput(name)}>{name}</button>)
                        : quickFillGroups.map(group => <div className="input-presets" role="group" aria-label={group.label} key={group.label}>
                        <span className="supporting">{group.label}</span>
                        {group.conditions.map(name => <button className="chip" type="button" disabled={pending || catalogPending} key={name}
                          onClick={() => fillDemoInput(name)}>{name}</button>)}
                      </div>)}
                      <div className="input-presets" role="group" aria-label="County examples">
                        <span className="supporting">County examples</span>
                        {(hostedDemo ? ["Asthma"] : ["Asthma", "COPD"]).map(name => <button className="chip" type="button" disabled={pending || catalogPending} key={name}
                          onClick={() => fillDemoInput(name, "26163")}>{name} + Wayne County</button>)}
                      </div>
                    </>}
                </fieldset>
                <RunFeedback activity={null} estimatedSeconds={null} problem={runProblem} />
                <button ref={entrySubmit} className="button primary" type="submit" disabled={pending || catalogPending}>
                  {needsStatusCheck ? "Check briefing status" : runProblem ? "Try again" : "Generate brief"}
                  <ArrowRight size={17} aria-hidden="true" />
                </button>
                {!showScenarios && <button type="button" className="button secondary" disabled={pending || catalogPending}
                  onClick={browseConditions}>{catalogPending ? "Loading condition list…" : "Browse condition examples"}</button>}
              </form>
              {notice === "empty" && <Notice>Enter a condition to start a briefing.</Notice>}
              {notice === "unresolved" && <Notice>{showScenarios
                ? "The simulated scenarios support adult asthma."
                : "Enter a condition name, such as sickle cell disease or endometriosis."}</Notice>}
              {notice === "catalog_error" && <Notice tone="error">The condition examples couldn’t load. Try again.</Notice>}
              {options.length > 0 && <section className="condition-options" aria-labelledby="condition-options-heading">
                <h2 id="condition-options-heading">Choose a condition</h2>
                <p className="supporting">{options.length === 1 && isRegistryLookup(options[0].scope)
                  ? "Collect public evidence for this condition, including health topics, guidelines, drug labels, and trials."
                  : "Confirm which condition you want the brief to cover."}</p>
                {options.map(option => <button className="button secondary condition-choice" key={option.scope.conditionId}
                  type="button" disabled={pending || catalogPending} onClick={() => {
                    setCondition(option.scope.condition);
                    void load(scenario, false, option.scope);
                  }}>
                  <span>{option.scope.condition}</span>
                  <span className="supporting">{option.coverage === "pilot" ? "Includes a bundled evidence pack" : "Collect public evidence"}</span>
                </button>)}
              </section>}
              {showScenarios && <p className="supporting">Simulated recovery scenarios use the adult asthma packet. <a href="/">Open live condition briefings</a>.</p>}
              {showScenarios && <div className="demo-controls"><label htmlFor="demo">Simulated scenario</label>
                <select id="demo" value={scenario} disabled={pending} onChange={event => { setScenario(event.target.value as Scenario); clearRun(); }}>
                  {scenarios.map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
                </select></div>}
            </div>
          </div>
        </section>}

        {redirect && <section className="redirect surface" aria-labelledby="redirect-title">
          <div className="section-heading">
            <span className="icon-tile"><ShieldCheck size={19} aria-hidden="true" /></span>
            <h2 id="redirect-title" ref={redirectHeading} tabIndex={-1}>Individual treatment questions</h2>
          </div>
          <p>For an individual dose or treatment decision, speak with a clinician. You can still review evidence for an adult population.</p>
          <button type="button" className="button secondary" disabled={pending} onClick={() => {
            if (brief) { setRedirect(false); title.current?.focus(); }
            else if (showScenarios) void load("saved", false, asthmaScope);
            else { setRedirect(false); entryField.current?.focus(); }
          }}>{brief ? "Return to the population briefing" : showScenarios ? "View adult asthma overview" : "Choose a condition"}</button>
        </section>}

        {brief && <>
          <header className="surface brief-heading">
            <div className="heading-row">
              <div className="brief-title">
                <BriefingMark />
                <div><p className="eyebrow">Condition briefing</p><h1 ref={title} tabIndex={-1}>{brief.scope.condition}</h1></div>
              </div>
              <button className="button secondary" type="button" onClick={startOver} disabled={pending}><Plus size={17} aria-hidden="true" /> Start new briefing</button>
            </div>
            <dl className="scope">
              <div><dt><Users size={18} aria-hidden="true" />Population</dt><dd>{brief.scope.population}</dd></div>
              <div><dt><Globe2 size={18} aria-hidden="true" />Care and approvals</dt><dd>United States</dd></div>
              <div><dt><CalendarDays size={18} aria-hidden="true" />Briefing date</dt><dd><time dateTime={brief.generatedAt}>{displayDate(brief.generatedAt)}</time></dd></div>
            </dl>
            {brief.scope.conditionId !== "asthma" && brief.scope.evidencePackVersion && <p className="supporting">
              Local pilot · Independent clinical review pending
            </p>}
            <nav className="section-nav" aria-label="Briefing sections">
              <a href="#care">Current care <ChevronRight size={15} aria-hidden="true" /></a>
              <a href="#pipeline">Treatments in development <ChevronRight size={15} aria-hidden="true" /></a>
              <a href="#organizations">Organizations involved <ChevronRight size={15} aria-hidden="true" /></a>
            </nav>
          </header>

          <div className={"workspace" + (selected ? " inspecting" : "")}>
            <div className="brief-content">
              <RunAnnouncement activity={activity} estimatedSeconds={estimatedSeconds} problem={runProblem} />
              <RunFeedback activity={activity} estimatedSeconds={estimatedSeconds} problem={runProblem} countyFips={countyFips} />
              {runProblem && <Notice tone={runProblem === "waiting" ? "neutral" : "error"}>
                <p>The previous briefing is still available.</p>
                <button type="button" className="button secondary" disabled={pending} onClick={retryBriefing}>{retryLabel}</button>
              </Notice>}
              {hasCallIssue && !registryNeedsRetry && !runProblem && <Notice tone="error">
                <strong>Some research calls couldn’t provide results.</strong>
                <p>The available evidence is shown below. <a href="#research-activity" onClick={() => researchActivity.current?.setAttribute("open", "")}>Review call outcomes</a>.</p>
                <button type="button" className="button secondary" disabled={pending} onClick={retryBriefing}>{retryLabel}</button>
              </Notice>}
              <section className="surface glance" aria-labelledby="glance-title">
                <div className="section-heading"><span className="icon-tile"><FileText size={18} aria-hidden="true" /></span><h2 id="glance-title">At a glance</h2></div>
                <div className="takeaways">
                  <div id="care" className="takeaway"><h3><BookOpen size={16} aria-hidden="true" /> Current care</h3><div>
                    {brief.care ? <>
                      <p>{brief.care.text}</p>
                      {citation(brief.care.citationId, "View guideline evidence")}
                    </> : <Notice tone={brief.careStatus === "unavailable" ? "error" : "neutral"}>
                      <strong>{brief.scope.evidencePackVersion === null ? "Guideline coverage gap" : brief.careStatus === "insufficient_evidence" ? "Insufficient guideline evidence" : "Current care unavailable"}</strong>
                      <p>{brief.careNote ?? "Guideline evidence is unavailable for this run."}</p>
                      {healthTopic && citation(healthTopic, "View live MedlinePlus overview")}
                      {!!literature && <p><a href="#collected-evidence-heading">Browse live guideline and review references</a></p>}
                    </Notice>}
                    {brief.care && <p className="supporting gap-note">{brief.careNote ?? "The guideline covers selected topics."} Local treatment patterns are outside scope.</p>}
                    {brief.additionalCare && brief.additionalCare.length > 0 && <details className="care-details">
                      <summary>More guideline findings <ChevronDown size={14} aria-hidden="true" /></summary>
                      {brief.additionalCare.map(claim => <div key={claim.citationId}>
                        <p>{claim.text}</p>{citation(claim.citationId, "View guideline evidence")}
                      </div>)}
                    </details>}
                  </div></div>
                  <div className="takeaway"><h3><FlaskConical size={16} aria-hidden="true" /> Treatments in development</h3><div>
                    {watch ? <><p><strong>What to watch</strong> · {watch.name} is listed in a Phase {trialPhases(watch).join(" / ")} study with no results posted.</p>
                      {citation(watch.id, watch.id, "record")}</> :
                      <p>{available ? "See the trial section for the current shortlist and filters." : "Trial evidence is unavailable in this run."}</p>}
                  </div></div>
                  <div className="takeaway"><h3><Building2 size={16} aria-hidden="true" /> Organizations involved</h3><div>
                    <p>{organizations.length ? organizations[0].name + " is a documented " + organizations[0].roles[0].role.toLowerCase() + " in the current shortlist." : "There are no organization roles linked to the trial rows shown."}</p>
                    {organizations.length > 0 && citation(organizations[0].roles[0].trialId, organizations[0].roles[0].trialId, "record")}
                  </div></div>
                </div>
              </section>

              {collectedPack && <section className="surface detail-section" aria-labelledby="collected-evidence-heading">
                <div className="section-heading"><span className="icon-tile"><BookOpen size={18} aria-hidden="true" /></span><div>
                  <h2 id="collected-evidence-heading">Live source evidence</h2>
                  <p className="supporting">Collected <time dateTime={collectedPack.collectedAt}>{displayTimestamp(collectedPack.collectedAt)}</time></p>
                </div></div>
                <div className="organization-list">
                  {packSections.map(({ provider, heading, publisher }) => {
                    const result = collectedPack.sources[provider];
                    return <div key={provider}>
                      <h3>{heading}</h3>
                      {result.status === "failed" && <p className="supporting">{publisher} was unavailable for this run.</p>}
                      {result.status === "empty" && <p className="supporting">{emptyResults[provider]} in {publisher}.</p>}
                      {result.citationIds.map(id => {
                        const source = brief.evidence[id];
                        const excerpt = provider === "healthTopics" ? source.fields.find(field => field.label === "Topic excerpt")?.value : null;
                        const type = provider === "practiceLiterature" ? source.fields.find(field => field.label === "Indexed publication type")?.value : null;
                        return <div key={id}>
                          <p>{citation(id, source.title)} {type && <span className="supporting">{type} · {source.sourceDate}</span>}</p>
                          {excerpt && <p>{excerpt}</p>}
                        </div>;
                      })}
                      {provider === "drugLabels" && result.status === "available" && <p className="supporting">Open each label to review its indication and eligible population.</p>}
                    </div>;
                  })}
                </div>
              </section>}

              <form className="surface follow-up" onSubmit={submitFollowUp}>
                <label htmlFor="follow-up"><span className="icon-tile"><MessageSquare size={17} aria-hidden="true" /></span> Ask a follow-up</label>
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
                  {!runProblem && <button type="button" className="button secondary" disabled={pending} onClick={retryBriefing}>{retryLabel}</button>}
                </Notice> : snapshotVisible && <p className="snapshot-note">Saved records from {displayDate(brief.snapshotDate)}.</p>}

                <div className="filters">
                  <div className="filter-field"><label htmlFor="trial-phase">Phase</label><select id="trial-phase" ref={phaseSelect} value={phase} onChange={event => changeFilters(event.target.value, status)}>
                    <option value="">All phases</option>{["1", "2", "3", "4"].map(value => <option key={value} value={value}>Phase {value}</option>)}
                  </select></div>
                  <div className="filter-field"><label htmlFor="registry-status">Registry status</label><select id="registry-status" value={status} onChange={event => changeFilters(phase, event.target.value)}>
                    <option value="">All statuses</option>{[...new Set(brief.trials.map(trial => trial.status).filter(Boolean))].map(value => <option key={value}>{value}</option>)}
                  </select></div>
                  {available && <span className="filter-count" role="status"><strong>{trials.length}</strong> matching studies in shortlist</span>}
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
                  {citation(brief.approval.citationId, "View reviewed FDA record")}
                </> : <p className="supporting">This brief has no verified U.S. approval evidence in scope.</p>}
              </section>

              <section id="organizations" className="surface detail-section">
                <div className="section-heading"><span className="icon-tile"><Building2 size={18} aria-hidden="true" /></span><div>
                  <h2>Organizations involved</h2><p className="supporting">Documented roles for the studies shown above.</p>
                </div></div>
                {organizations.length ? <ul className="organization-list">{organizations.map(org => <li key={org.name}>
                  <h3>{org.name}</h3>{org.roles.map(({ role, trialId }) => <p key={role + trialId}>{role} {citation(trialId, trialId, "record")}</p>)}
                </li>)}</ul> : <p className="supporting">{available ? "No organization roles are available for the studies shown." : "Organization roles are unavailable because live trial evidence couldn’t be retrieved."}</p>}
              </section>

              {brief.burden && brief.burden.status !== "not_requested" && <section className="surface detail-section">
                <div className="section-heading"><span className="icon-tile"><MapPin size={18} aria-hidden="true" /></span><h2>Community burden</h2></div>
                {brief.burden.status === "available" && brief.burden.evidence ? <>
                  <p>{brief.burden.location} · {brief.burden.year} modeled prevalence. {brief.burden.evidence.title} {brief.burden.prevalence}% (95% CI {brief.burden.lower95}–{brief.burden.upper95}%).</p>
                  {citation(brief.burden.evidence.id, "View CDC evidence")}
                </> : <Notice tone={brief.burden.status === "unavailable" ? "error" : "neutral"}>
                  <strong>{brief.burden.status === "unavailable" ? "County estimate unavailable" : "No county estimate published"}</strong>
                  <p>{brief.burden.reason}</p>
                </Notice>}
              </section>}

              <details id="research-activity" className="surface activity" ref={researchActivity}>
                <summary><span className="icon-tile"><BookOpen size={17} aria-hidden="true" /></span> View research activity <ChevronDown className="disclosure-icon" size={18} aria-hidden="true" /></summary>
                <dl className="evidence-fields">
                  <div><dt>Source</dt><dd>ClinicalTrials.gov</dd></div>
                  <div><dt>Evidence mode</dt><dd>{snapshotVisible ? "Saved records" : brief.registry === "outage" && brief.activity ? "Registry unavailable" : brief.registry === "partial" ? "Partial live search" : brief.activity ? "Live search" : "Simulated registry response"}</dd></div>
                  <div><dt>Briefing scope</dt><dd>{brief.scope.condition} · {brief.scope.population} · International trial records</dd></div>
                  {brief.activity && <>
                    <div><dt>Tool</dt><dd>{brief.activity.tool}</dd></div>
                    <div><dt>Tool selection</dt><dd>{isRegistryLookup(brief.scope) ? "Confirmed condition" : brief.activity.selection === "model" ? "Selected by the model" : "Application default"}</dd></div>
                    <div><dt>Validated arguments</dt><dd>{brief.activity.arguments.condition} · {brief.activity.arguments.population}</dd></div>
                    <div><dt>Registry processing time</dt><dd>{brief.activity.registryProcessedAt ?? "Unavailable"}</dd></div>
                  </>}
                  <div><dt>Result</dt><dd>{available ? brief.trials.length + " shortlist records" + (brief.activity ? " from " + brief.activity.candidates + " candidates" : "") : "Registry unavailable"}</dd></div>
                </dl>
                {outcomes && Object.keys(outcomes).length > 0 && <>
                  <h3 className="activity-heading">Source outcomes</h3>
                  <dl className="evidence-fields">
                    {researchOperations.map(operation => {
                      const outcome = outcomes[operation];
                      if (!outcome) return null;
                      return <div key={operation}>
                        <dt>{researchLabels[operation]}</dt>
                        <dd className={outcome === "failed" ? "call-failed" : undefined}>{researchResult(operation, outcome)}</dd>
                      </div>;
                    })}
                    {brief.approval && <div><dt>FDA · Regulatory evidence</dt><dd>Reviewed record used</dd></div>}
                  </dl>
                </>}
                {sourceCalls.length > 0 ? <>
                  <h3 className="activity-heading">API calls</h3>
                  <div className="source-calls">
                    {sourceCalls.map(call => <ResearchCallDetails
                      key={call.operation + "/" + call.attempt} call={call}
                      showCitation={id => citation(id, brief.evidence[id].title)}
                    />)}
                  </div>
                </> : brief.activity && <p className="supporting activity-heading">
                  This run has no recorded request details. Generate a fresh briefing to inspect its API calls.
                </p>}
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

const sourceCallLabels: Record<string, string> = {
  "medlineplus.health_topics": "MedlinePlus · Health topics",
  "pubmed.search": "PubMed · Search",
  "pubmed.summaries": "PubMed · Record summaries",
  "openfda.drug_labels": "openFDA · Drug labels",
  "ollama.chat": "Ollama · Trial tool selection",
  "clinicaltrials.studies.phase3": "ClinicalTrials.gov · Phase 3 search",
  "clinicaltrials.studies.phase2": "ClinicalTrials.gov · Phase 2 search",
  "clinicaltrials.studies.na": "ClinicalTrials.gov · Studies without a phase",
  "clinicaltrials.studies.condition": "ClinicalTrials.gov · All-phase condition search",
  "clinicaltrials.version": "ClinicalTrials.gov · Processing timestamp",
  "cdc.places": "CDC PLACES · County estimate",
};

function ResearchCallDetails({ call, showCitation }: { call: SourceCall; showCitation: (id: string) => ReactNode }) {
  const { method, endpoint, parameters } = call.request;
  const status = call.httpStatus === null ? "No HTTP response" : `HTTP ${call.httpStatus}`;
  return <details className="source-call">
    <summary>
      <span>{sourceCallLabels[call.operation] ?? call.operation}</span>
      <span className={call.errorCode ? "call-failed source-call-status" : "source-call-status"}>
        Attempt {call.attempt} · {status}{call.errorCode ? " · Failed" : ""}
      </span>
      <ChevronDown className="disclosure-icon" size={16} aria-hidden="true" />
    </summary>
    <div className="source-call-body">
      <dl>
        <div><dt>Endpoint</dt><dd><code>{method} {endpoint}</code></dd></div>
        <div><dt>{method === "GET" ? "Query parameters" : "Request settings"}</dt><dd>
          {Object.keys(parameters).length ? <pre>{JSON.stringify(parameters, null, 2)}</pre> : "None"}
          {call.operation === "ollama.chat" && <p className="supporting">Shows generation settings. Prompt and schema are omitted.</p>}
        </dd></div>
        <div><dt>Captured response</dt><dd>
          {call.result ? <pre>{JSON.stringify(call.result.values, null, 2)}</pre> : <p>
            {call.errorCode?.replaceAll("_", " ") ?? "No result"}{call.willRetry ? " · Retried" : ""}
          </p>}
        </dd></div>
      </dl>
      {!!call.result?.citationIds.length && <div className="activity-records">
        {call.result.citationIds.map(id => <span key={id}>{showCitation(id)}</span>)}
      </div>}
    </div>
  </details>;
}

function Notice({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "error" }) {
  return <div className={"notice " + tone} role="status"><CircleAlert size={18} aria-hidden="true" /><div>{children}</div></div>;
}
