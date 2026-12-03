"use client";

import { useEffect, useRef } from "react";
import { ArrowUpRight, BookOpen, X } from "lucide-react";
import { displayTimestamp, type Evidence } from "../lib/briefing";

const originalLabels = {
  "Guideline evidence": "Open guideline section",
  "Study record evidence": "Open study record",
  "FDA evidence": "Open FDA evidence",
  "CDC evidence": "Open CDC dataset",
};

export function EvidencePanel({ source, claim, onClose }: {
  source: Evidence;
  claim?: string;
  onClose: () => void;
}) {
  const closeButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    closeButton.current?.focus();
  }, [source.id]);

  return (
    <aside className="evidence-panel" id="evidence-panel" aria-labelledby="evidence-title"
      onKeyDown={event => { if (event.key === "Escape") onClose(); }}>
      <header className="panel-heading">
        <span><BookOpen size={17} aria-hidden="true" /> {source.kind}</span>
        <button className="icon-button" type="button" ref={closeButton} aria-label="Close evidence" onClick={onClose}>
          <X size={19} aria-hidden="true" />
        </button>
      </header>
      <div className="evidence-body">
        <h2 id="evidence-title">{source.title}</h2>
        <p className="supporting">{source.publisher} · {source.location}</p>
        {claim && <div className="claim"><strong>Briefing claim</strong><p>{claim}</p></div>}
        <dl className="evidence-fields">
          {source.fields.map(({ label, value }) => <div key={label + value}><dt>{label}</dt><dd>{value}</dd></div>)}
          <div><dt>Source date</dt><dd>{source.sourceDate}</dd></div>
          <div><dt>Retrieved</dt><dd><time dateTime={source.retrievedAt}>{displayTimestamp(source.retrievedAt)}</time></dd></div>
        </dl>
        <a className="source-link" href={source.url} target="_blank" rel="noreferrer">
          {originalLabels[source.kind]} <ArrowUpRight size={16} aria-hidden="true" />
        </a>
      </div>
    </aside>
  );
}
