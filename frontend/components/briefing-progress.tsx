import { BookOpen, Check, CircleAlert, FileCheck2, FlaskConical, ListFilter, MapPin } from "lucide-react";
import type { Ref } from "react";
import type { RunStage } from "../lib/briefing";

export type RunActivity = RunStage | "starting" | "checking" | "queued" | "working" | "demo";
export type RunProblem = "failed" | "submit" | "capacity" | "status" | "waiting";

const activityMessages: Record<RunActivity, string> = {
  starting: "Starting your briefing…",
  checking: "Checking briefing status…",
  queued: "Briefing queued…",
  working: "Working on your briefing…",
  demo: "Loading the demo briefing…",
  guidelines: "Collecting care and regulatory sources…",
  prepare_trial_search: "Preparing the clinical trial search…",
  trial_search: "Searching ClinicalTrials.gov…",
  community_burden: "Checking CDC data for your county…",
  validate_brief: "Assembling the brief and checking citations…",
};

const problems: Record<RunProblem, { title: string; detail: string }> = {
  failed: { title: "The briefing couldn’t be generated", detail: "Try again with the same inputs." },
  submit: { title: "Briefing service temporarily unavailable", detail: "Your condition and county are still entered. Try again in a moment." },
  capacity: { title: "The demo has reached its hourly limit", detail: "Try again later to generate a live briefing." },
  status: { title: "Connection to the briefing was interrupted", detail: "Check the status to reconnect to your run." },
  waiting: { title: "Your briefing is taking longer", detail: "It was still in progress at the last check. Check the status to continue." },
};

const overdueMessage = "Taking longer than estimated";

const milestones = [
  { id: "guidelines", label: "Care and regulatory sources", icon: BookOpen },
  { id: "prepare_trial_search", label: "Trial search setup", icon: ListFilter },
  { id: "trial_search", label: "Clinical trial records", icon: FlaskConical },
  { id: "community_burden", label: "County-level data", icon: MapPin },
  { id: "validate_brief", label: "Brief and citations", icon: FileCheck2 },
] as const;

type Feedback = { activity: RunActivity | null; estimatedSeconds: number | null; problem: RunProblem | null };

function milestonesFor(countyFips?: string) {
  return milestones.filter(step => step.id !== "community_burden" || countyFips);
}

function estimateLabel(activity: RunActivity, seconds: number | null) {
  if (activity === "demo") return "Usually ready in a few seconds";
  if (seconds === null) return "Estimating time remaining…";
  if (seconds === 0) return overdueMessage;
  const rounded = Math.ceil(seconds / 5) * 5;
  return activity === "queued" ? `About ${rounded} sec once research starts` : `About ${rounded} sec left`;
}

function ProgressTrack({ current, total }: { current: number; total: number }) {
  const known = current >= 0;
  return <div
    className="progress-track"
    data-mode={known ? "phases" : "waiting"}
    role="progressbar"
    aria-label="Briefing progress"
    aria-valuemin={0}
    aria-valuemax={total}
    aria-valuenow={known ? current : undefined}
    aria-valuetext={known ? `${current} of ${total} phases finished` : undefined}
  ><span style={known ? { width: `${current / total * 100}%` } : undefined} /></div>;
}

export function BriefingMark({ compact = false }: { compact?: boolean }) {
  return <span className={compact ? "scopeleaf-mark compact" : "scopeleaf-mark"} aria-hidden="true" />;
}

export function RunAnnouncement({ activity, estimatedSeconds, problem }: Feedback) {
  return <p className="visually-hidden" role="status" aria-atomic="true">
    {activity ? activityMessages[activity] + (estimatedSeconds === 0 ? " " + overdueMessage + "." : "")
      : problem ? problems[problem].title + ". " + problems[problem].detail : ""}
  </p>;
}

export function BriefingProgress({ activity, estimatedSeconds, condition, countyFips, headingRef }: {
  activity: RunActivity;
  estimatedSeconds: number | null;
  condition: string | null;
  countyFips: string;
  headingRef: Ref<HTMLHeadingElement>;
}) {
  const steps = milestonesFor(countyFips);
  const current = steps.findIndex(step => step.id === activity);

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
        <p className="progress-eta">{estimateLabel(activity, estimatedSeconds)}</p>
        <ProgressTrack current={current} total={steps.length} />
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
    </div>
  </div>;
}

export function RunFeedback({ activity, estimatedSeconds, problem, countyFips }: Feedback & { countyFips?: string }) {
  if (problem) {
    const { title, detail } = problems[problem];
    return <div className="run-feedback" data-tone={problem === "failed" ? "error" : "caution"}>
      <span className="feedback-icon"><CircleAlert size={18} aria-hidden="true" /></span>
      <div><p>{title}</p><p>{detail}</p></div>
    </div>;
  }
  if (!activity) return null;
  const steps = milestonesFor(countyFips);
  return <div className="run-feedback" data-tone="progress">
    <div>
      <p>{activityMessages[activity]}</p>
      <p className="progress-eta">{estimateLabel(activity, estimatedSeconds)}</p>
      <ProgressTrack current={steps.findIndex(step => step.id === activity)} total={steps.length} />
    </div>
  </div>;
}
