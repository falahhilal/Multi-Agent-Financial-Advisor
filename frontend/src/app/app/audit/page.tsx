'use client';

import Link from 'next/link';
import { useState } from 'react';
import { ArrowUpRight, ChevronDown, ChevronUp, FileClock, Info } from 'lucide-react';
import { useLatestRun } from '@/lib/run-store';

const actors: Record<string, string> = {
  risk_profiler: 'Risk Profiler', macro: 'Macro Agent', sector: 'Sector Analyst',
  debate_facilitator: 'Debate Facilitator', quant: 'Quant engine', portfolio_constructor: 'Portfolio Constructor'
};

export default function AuditPage() {
  const { run, ready } = useLatestRun();
  const [expanded, setExpanded] = useState<number[]>([]);
  if (!ready) return <div className="dashboard-page" aria-busy="true"/>;
  const events = run?.portfolio?.audit_trail ?? [];
  const toggle = (sequence: number) => setExpanded((current) => current.includes(sequence) ? current.filter((value) => value !== sequence) : [...current, sequence]);
  const expandAll = () => setExpanded(expanded.length === events.length ? [] : events.map((event) => event.sequence));

  return <div className="dashboard-page">
    <div className="page-heading"><div><div className="eyebrow eyebrow-dark">TRANSPARENCY & TRACEABILITY</div><h1>Decision audit trail<span className="gold-text">.</span></h1><p>Inspect the actual allocation decisions and citations from the latest run.</p></div>{events.length > 0 && <button className="button button-outline" onClick={expandAll}>{expanded.length === events.length ? 'Collapse all' : 'Expand all'}</button>}</div>
    {!run ? <div className="inspector-empty"><div className="inspector-icon"><Info size={22}/></div><h2>No recommendation yet</h2><p>Submit the questionnaire to view audit events from a portfolio run.</p><Link href="/app/create" className="button button-dark">New analysis <ArrowUpRight size={15}/></Link></div> : events.length === 0 ? <div className="inspector-empty"><div className="inspector-icon"><Info size={22}/></div><h2>No audit events in this run</h2><p>{run.portfolio ? 'The portfolio output contains no audit entries.' : run.error ?? 'This run did not return a portfolio audit trail.'}</p></div> : <div className="audit-timeline">{events.map((event) => {
      const isExpanded = expanded.includes(event.sequence);
      return <article className={`audit-entry ${isExpanded ? 'expanded' : ''}`} key={event.sequence}>
        <div className="timeline-marker">{String(event.sequence).padStart(2, '0')}</div>
        <div className="audit-entry-card"><button className="audit-toggle" onClick={() => toggle(event.sequence)} aria-expanded={isExpanded}>
          <div className="audit-meta"><span>{new Date(event.timestamp).toLocaleString()}</span><b>{actors[event.actor] ?? event.actor}</b></div>
          <div className="audit-title-row"><h2>{event.step.replaceAll('_', ' ')}</h2>{isExpanded ? <ChevronUp size={17}/> : <ChevronDown size={17}/>}</div>
        </button>{isExpanded && <div className="audit-detail"><p>{event.explanation}</p>{event.debate_round != null && <div className="constraint-strip">Debate round {event.debate_round}</div>}{event.argument_id && <div className="constraint-strip">Argument {event.argument_id}</div>}{event.source_citation_ids?.length ? <div className="audit-source"><FileClock size={14}/><span>Sources: {event.source_citation_ids.join(', ')}</span></div> : null}</div>}</div>
      </article>;
    })}</div>}
  </div>;
}
