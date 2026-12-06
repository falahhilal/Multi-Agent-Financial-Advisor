'use client';

import Link from 'next/link';
import { Activity, ArrowUpRight, Clock3, Plus, ShieldCheck, Wallet } from 'lucide-react';
import { fmtPKR } from '@/lib/demo-data';
import { useLatestRun } from '@/lib/run-store';
import type { UniverseSummary } from '@/lib/universe';

const agents = [
  ['risk_profiler', 'Risk Profiler'], ['macro', 'Macro Agent'], ['sector', 'Sector Analyst'],
  ['debate', 'Debate Agent'], ['portfolio_constructor', 'Portfolio Constructor']
] as const;
const colors = ['#b69a68', '#9dabb8', '#7d91a5', '#c5b99f', '#667e92', '#b9c1c8', '#e5e1d8'];
const pct = (value: number) => `${value.toFixed(2)}%`;

export function OverviewDashboard({ universe }: { universe: UniverseSummary }) {
  const { run, ready } = useLatestRun();
  if (!ready) return <div className="dashboard-page" aria-busy="true"/>;
  const portfolio = run?.portfolio;
  const allocations = portfolio?.allocations ?? [];
  const total = allocations.reduce((sum, asset) => sum + Number(asset.weight_pct), 0);
  const equity = allocations.filter((asset) => asset.ticker !== 'CASH').reduce((sum, asset) => sum + Number(asset.weight_pct), 0);
  const cash = allocations.filter((asset) => asset.ticker === 'CASH').reduce((sum, asset) => sum + Number(asset.weight_pct), 0);
  let offset = 0;
  const gradient = allocations.length ? `conic-gradient(${allocations.map((asset, index) => {
    const weight = Math.max(0, Number(asset.weight_pct));
    const start = offset;
    offset += weight;
    return `${colors[index % colors.length]} ${start}% ${offset}%`;
  }).join(',')})` : undefined;
  const stepMap = new Map((run?.steps ?? []).map((item) => [item.step, item.status]));
  const date = run?.metadata.finished_at ? new Date(run.metadata.finished_at).toLocaleString() : run?.as_of_date ?? '—';

  return <div className="dashboard-page">
    <div className="page-heading"><div><div className="eyebrow eyebrow-dark">PORTFOLIO WORKSPACE</div><h1>Overview<span className="gold-text">.</span></h1><p>Your latest recommendation and research universe.</p></div><Link href="/app/create" className="button button-dark"><Plus size={16}/> New analysis</Link></div>
    {!run ? <div className="inspector-empty"><div className="inspector-icon"><Activity size={22}/></div><h2>No recommendation yet</h2><p>Complete the questionnaire to see your portfolio and the status of each analysis stage.</p></div> : <>
      <div className="metric-cards overview-run-metrics">
        <article className="metric-card"><div className="metric-label"><span>Portfolio value</span><Wallet size={17}/></div><strong>{portfolio ? fmtPKR(Number(portfolio.total_portfolio_value_pkr)) : 'Not available'}</strong><small>{portfolio ? 'From the latest constructor output' : 'No portfolio output in this run'}</small></article>
        <article className="metric-card"><div className="metric-label"><span>Risk profile</span><ShieldCheck size={17}/></div><strong className="capitalize">{run.risk_profile?.constraints.risk_level ?? 'Not available'}</strong><small>{run.risk_profile ? `${run.risk_profile.constraints.time_horizon} horizon` : 'No risk profile returned'}</small></article>
        <article className="metric-card"><div className="metric-label"><span>Latest analysis</span><Clock3 size={17}/></div><strong className="capitalize">{run.status}</strong><small>{date} · as of {run.as_of_date}</small></article>
        <article className="metric-card"><div className="metric-label"><span>Equity allocation</span><Activity size={17}/></div><strong>{portfolio ? pct(equity) : 'Not available'}</strong><small>{portfolio ? `Cash ${pct(cash)}` : 'No allocation returned'}</small></article>
      </div>
      {run.error && <div className="form-note" role="alert">{run.error}</div>}
      <div className="overview-grid overview-run-grid"><section className="overview-main">
        <div className="panel allocation-panel"><div className="panel-head"><div><h2>Latest allocation</h2><p>Weights returned by the Portfolio Constructor</p></div><Link href="/app/portfolio" className="panel-link">View portfolio <ArrowUpRight size={14}/></Link></div>
          {allocations.length ? <div className="allocation-visual"><div className="donut-chart" style={{ background: gradient }}><div className="donut-center"><strong>{pct(total)}</strong><span>Allocated</span></div></div><div className="allocation-legend">{allocations.map((asset, index) => <div key={`${asset.ticker}-${index}`} className="legend-row"><i className="legend-swatch" style={{ background: colors[index % colors.length] }}/><span>{asset.ticker === 'CASH' ? 'Cash' : asset.ticker}</span><b>{pct(Number(asset.weight_pct))}</b></div>)}</div></div> : <div className="run-empty-inline">This run did not return an allocation.</div>}
        </div>
        <div className="panel agents-panel"><div className="panel-head"><div><h2>Agent workspace</h2><p>Execution status from this run</p></div><Link href="/app/analysis" className="panel-link">View analysis <ArrowUpRight size={14}/></Link></div><div className="agent-status-list">{agents.map(([key, name], index) => {
          const status = stepMap.get(key);
          return <div className="agent-status-row" key={key}><div className="agent-number">0{index + 1}</div><div className="agent-status-copy"><b>{name}</b><span>{run.steps.find((item) => item.step === key)?.error ?? 'Pipeline stage'}</span></div><span className={`status-chip status-${status === 'succeeded' ? 'complete' : status ?? 'pending'}`}>{status ?? 'not recorded'}</span></div>;
        })}</div></div>
      </section><aside className="overview-side">
        <div className="panel side-info"><div className="panel-head"><h2>Research universe</h2><span className="info-tag">{universe.version}</span></div><div className="universe-number"><strong>{universe.companies.length}</strong><span>PSX stocks{universe.hasCash ? ' + CASH' : ''}</span></div><p className="universe-summary">The configured universe includes {universe.sectors.length} sectors. Portfolio selection is limited to the tickers in this versioned file.</p><div className="universe-sectors">{universe.sectors.map((sector) => <span key={sector}>{sector}</span>)}</div></div>
        <div className="panel side-info"><div className="panel-head"><h2>Current run</h2><Link href="/app/runs" className="panel-link">Inspect <ArrowUpRight size={14}/></Link></div><p className="universe-summary">Run {run.metadata.run_id} · {run.status} · {run.as_of_date}</p><p className="universe-summary">{portfolio ? `Equity ${pct(equity)} · cash ${pct(cash)}` : 'No portfolio output was returned.'}</p></div>
      </aside></div>
    </>}
  </div>;
}
