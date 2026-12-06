'use client';

import Link from 'next/link';
import { ArrowLeft, Braces, Info } from 'lucide-react';
import { useLatestRun } from '@/lib/run-store';

const stepNames: Record<string, string> = {
  risk_profiler: 'Risk Profiler', macro: 'Macro Agent', sector: 'Sector Analyst',
  debate: 'Debate Facilitator', portfolio_constructor: 'Portfolio Constructor'
};
const statusClass: Record<string, string> = { succeeded: 'complete', failed: 'failed', skipped: 'skipped' };
const duration = (start?: string | null, finish?: string | null) => {
  if (!start || !finish) return null;
  const milliseconds = Date.parse(finish) - Date.parse(start);
  return Number.isFinite(milliseconds) && milliseconds >= 0 ? `${(milliseconds / 1000).toFixed(1)} s` : null;
};

export default function RunsPage() {
  const { run, ready } = useLatestRun();
  if (!ready) return <div className="dashboard-page" aria-busy="true"/>;
  return <div className="dashboard-page">
    <div className="page-heading"><div><div className="eyebrow eyebrow-dark">RUN INSPECTOR</div><h1>Recommendation run<span className="gold-text">.</span></h1><p>Session-level details for the latest submitted run.</p></div><Link href="/app" className="back-link"><ArrowLeft size={15}/> Overview</Link></div>
    {!run ? <div className="inspector-empty"><div className="inspector-icon"><Braces size={26}/></div><h2>No run in this session</h2><p>Submit the questionnaire to inspect a recommendation run. Runs are available for this browser session.</p></div> : <>
      <div className="run-inspector-grid">
        <div className="panel summary-tile"><span>Run ID</span><strong className="run-id">{run.metadata.run_id}</strong></div>
        <div className="panel summary-tile"><span>Status</span><strong className="capitalize">{run.status}</strong></div>
        <div className="panel summary-tile"><span>As-of date</span><strong>{run.as_of_date}</strong></div>
        <div className="panel summary-tile"><span>Universe version</span><strong>{run.metadata.universe_version ?? 'Not recorded'}</strong></div>
      </div>
      <div className="panel inspector-metadata"><div className="panel-head"><div><h2>Run metadata</h2><p>Available reproducibility details</p></div></div><dl className="metadata-grid">
        <div><dt>Started</dt><dd>{run.metadata.started_at ? new Date(run.metadata.started_at).toLocaleString() : 'Not recorded'}</dd></div>
        <div><dt>Finished</dt><dd>{run.metadata.finished_at ? new Date(run.metadata.finished_at).toLocaleString() : 'Not recorded'}</dd></div>
        <div><dt>Git SHA</dt><dd>{run.metadata.git_sha ?? 'Not recorded'}</dd></div>
        {Object.entries(run.metadata.component_versions ?? {}).map(([name, value]) => <div key={name}><dt>{name.replaceAll('_', ' ')}</dt><dd>{value}</dd></div>)}
      </dl></div>
      <div className="pipeline-list run-step-list"><h2>Agent and pipeline stages</h2>{run.steps.map((step, index) => <article className="pipeline-card" key={`${step.step}-${index}`}><div className="pipeline-step">0{index + 1}</div><div className="pipeline-body"><div className="pipeline-top"><div><h2>{stepNames[step.step] ?? step.step}</h2><span>{step.started_at ? new Date(step.started_at).toLocaleString() : 'Start time not recorded'}{duration(step.started_at, step.finished_at) ? ` · ${duration(step.started_at, step.finished_at)}` : ''}</span></div><span className={`status-chip status-${statusClass[step.status] ?? 'pending'}`}>{step.status}</span></div>{step.error && <p role="alert">{step.error}</p>}</div></article>)}</div>
      {(run.error || run.failed_step) && <div className="form-note" role="alert"><Info size={16}/><span>{run.failed_step ? `${stepNames[run.failed_step] ?? run.failed_step} failed. ` : ''}{run.error}</span></div>}
    </>}
  </div>;
}
