"use client";

import { useEffect, useRef } from "react";
import { ArrowUpRight, BookOpen, FlaskConical, MapPin, ShieldCheck, X } from "lucide-react";
import { displayTimestamp, type Evidence } from "../lib/briefing";

const originalLabels = {
  "Guideline evidence": "Open guideline section",
  "Study record evidence": "Open study record",
  "FDA evidence": "Open FDA evidence",
  "CDC evidence": "Open CDC dataset",
  "Health topic evidence": "Open MedlinePlus topic",
  "Literature evidence": "Open PubMed record",
  "Drug label reference": "Open DailyMed label",
};

const sourceIcons = {
  "Guideline evidence": BookOpen,
  "Study record evidence": FlaskConical,
  "FDA evidence": ShieldCheck,
  "CDC evidence": MapPin,
  "Health topic evidence": BookOpen,
  "Literature evidence": BookOpen,
  "Drug label reference": ShieldCheck,
};

export function EvidencePanel({ source, claim, onClose }: {
  source: Evidence;
  claim?: string;
  onClose: () => void;
}) {
  const closeButton = useRef<HTMLButtonElement>(null);
  const SourceIcon = sourceIcons[source.kind];

  useEffect(() => {
    closeButton.current?.focus();
  }, [source.id]);

  return (
    <aside className="evidence-panel" id="evidence-panel" aria-labelledby="evidence-title"
      onKeyDown={event => { if (event.key === "Escape") onClose(); }}>
      <header className="panel-heading">
        <div className="panel-toolbar">
          <p className="panel-type"><span className="icon-tile"><SourceIcon size={18} aria-hidden="true" /></span>{source.kind}</p>
          <button className="icon-button" type="button" ref={closeButton} aria-label="Close evidence" onClick={onClose}>
            <X size={19} aria-hidden="true" />
          </button>
        </div>
        <h2 id="evidence-title">{source.title}</h2>
        <p className="supporting">{source.publisher} · {source.location}</p>
      </header>
      <div className="evidence-body">
        {claim && <div className="claim"><strong>Briefing claim</strong><p>{claim}</p></div>}
        <dl className="evidence-fields">
          {source.fields.map(({ label, value }) => <div key={label + value}><dt>{label}</dt><dd>{value}</dd></div>)}
        </dl>
        <dl className="source-dates">
          <div><dt>Source date</dt><dd>{source.sourceDate}</dd></div>
          <div><dt>Retrieved</dt><dd><time dateTime={source.retrievedAt}>{displayTimestamp(source.retrievedAt)}</time></dd></div>
        </dl>
        <a className="button secondary source-link" href={source.url} target="_blank" rel="noreferrer">
          {originalLabels[source.kind]} <ArrowUpRight size={16} aria-hidden="true" />
        </a>
      </div>
    </aside>
  );
}
