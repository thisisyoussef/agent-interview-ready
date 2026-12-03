import { BookOpen, Check, CircleAlert, FileCheck2, FlaskConical, MapPin } from "lucide-react";
import type { Ref } from "react";
import type { RunStage } from "../lib/briefing";

export type RunActivity = RunStage | "starting" | "checking" | "queued" | "working" | "demo";
export type RunProblem = "failed" | "submit" | "status" | "waiting";

const activityMessages: Record<RunActivity, string> = {
  starting: "Starting your briefing…",
  checking: "Checking briefing status…",
  queued: "Briefing queued…",
  working: "Working on your briefing…",
  demo: "Loading the demo briefing…",
  guidelines: "Reviewing guideline evidence…",
  prepare_trial_search: "Preparing the clinical trial search…",
  trial_search: "Searching ClinicalTrials.gov…",
  community_burden: "Checking CDC data for your county…",
  validate_brief: "Assembling the brief and checking citations…",
};

const problems: Record<RunProblem, { title: string; detail: string }> = {
  failed: { title: "The briefing couldn’t be generated", detail: "Try again with the same inputs." },
  submit: { title: "We couldn’t confirm your request", detail: "Try again to continue with the same request." },
  status: { title: "Connection to the briefing was interrupted", detail: "Check the status to reconnect to your run." },
  waiting: { title: "Your briefing is taking longer", detail: "It was still in progress at the last check. Check the status to continue." },
};

const slowMessage = "Still working. Keep this tab open to see the result.";

const milestones = [
  { id: "guidelines", label: "Guideline evidence", icon: BookOpen },
  { id: "trial_search", label: "Clinical trial records", icon: FlaskConical },
  { id: "community_burden", label: "County-level data", icon: MapPin },
  { id: "validate_brief", label: "Brief and citations", icon: FileCheck2 },
] as const;

type Feedback = { activity: RunActivity | null; slow: boolean; problem: RunProblem | null };

export function BriefingMark({ compact = false }: { compact?: boolean }) {
  return <span className={compact ? "scopeleaf-mark compact" : "scopeleaf-mark"} aria-hidden="true" />;
}

export function RunAnnouncement({ activity, slow, problem }: Feedback) {
  return <p className="visually-hidden" role="status" aria-atomic="true">
    {activity ? activityMessages[activity] + (slow ? " " + slowMessage : "")
      : problem ? problems[problem].title + ". " + problems[problem].detail : ""}
  </p>;
}

export function BriefingProgress({ activity, slow, condition, countyFips, headingRef }: {
  activity: RunActivity;
  slow: boolean;
  condition: string | null;
  countyFips: string;
  headingRef: Ref<HTMLHeadingElement>;
}) {
  const steps = milestones.filter(step => step.id !== "community_burden" || countyFips);
  const current = steps.findIndex(step => step.id === (activity === "prepare_trial_search" ? "trial_search" : activity));

  return <div className="intake-layout briefing-progress">
    <div className="intake-intro">
      <BriefingMark />
      <h1 tabIndex={-1} ref={headingRef}>Building your briefing</h1>
      <div className="progress-scope">
        <strong>{condition ?? "Checking condition coverage"}</strong>
        <span>U.S. care and approvals{countyFips && <> <span className="progress-county">FIPS {countyFips}</span></>}</span>
      </div>
    </div>
    <div className="progress-detail">
      <div className="progress-summary">
        <h2>{activity === "demo" ? "Demo briefing" : "Research activity"}</h2>
        <p key={activity} className="progress-message">{activityMessages[activity]}</p>
        <div className="progress-track" aria-hidden="true"><span /></div>
      </div>
      {activity !== "demo" && <ol className="progress-steps" aria-label="Briefing milestones">
        {steps.map(({ id, label, icon: Icon }, index) => {
          const state = index === current ? "current" : index < current ? "finished" : "upcoming";
          return <li key={id} data-state={state} aria-current={state === "current" ? "step" : undefined}>
            <span className="progress-step-icon"><Icon aria-hidden="true" size={17} strokeWidth={1.8} /></span>
            <span>{label}<span className="visually-hidden">{state === "finished" ? " finished" : ""}</span></span>
            {state === "finished" && <Check className="progress-step-check" aria-hidden="true" size={16} strokeWidth={2.3} />}
            {state === "current" && <span className="progress-step-dot" aria-hidden="true" />}
          </li>;
        })}
      </ol>}
      {slow && <p className="progress-note">{slowMessage}</p>}
    </div>
  </div>;
}

export function RunFeedback({ activity, slow, problem }: Feedback) {
  if (problem) {
    const { title, detail } = problems[problem];
    return <div className="run-feedback" data-tone={problem === "failed" ? "error" : "caution"}>
      <span className="feedback-icon"><CircleAlert size={18} aria-hidden="true" /></span>
      <div><p>{title}</p><p>{detail}</p></div>
    </div>;
  }
  if (!activity) return null;
  return <div className="run-feedback" data-tone="progress">
    <div>
      <p>{activityMessages[activity]}</p>
      {slow && <p>{slowMessage}</p>}
      <div className="progress-track" aria-hidden="true"><span /></div>
    </div>
  </div>;
}
