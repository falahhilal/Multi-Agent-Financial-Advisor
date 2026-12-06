'use client';

import Link from 'next/link';
import { ArrowUpRight, Info, LockKeyhole } from 'lucide-react';
import { fmtPKR } from '@/lib/demo-data';
import { useLatestRun } from '@/lib/run-store';
import type { components } from '@/types/api.generated';

type MarketResult = components['schemas']['MacroAgentOutput'] | components['schemas']['SectorAgentOutput'];
type Citation = components['schemas']['SourceCitation'];

const names: Record<string, string> = { risk_profiler: 'Risk Profiler', macro: 'Macro Agent', sector: 'Sector Analyst', debate: 'Debate Facilitator', portfolio_constructor: 'Portfolio Constructor' };
const pct = (value: number | string) => `${Number(value).toFixed(2)}%`;
const citations = (sources?: Citation[]) => sources?.length ? <div className="constraint-strip">Evidence: {sources.map((source, index) => <span key={source.source_id}>{index ? ' · ' : ''}{source.url ? <a href={source.url} target="_blank" rel="noreferrer">{source.source_name}</a> : source.source_name}</span>)}</div> : null;

function MarketAgent({ title, result }: { title: string; result: MarketResult }) {
  return <div className="pipeline-body">
    <div className="pipeline-top"><div><h2>{title}</h2><span>Confidence {pct(Number(result.confidence_score) * 100)}</span></div><span className={`status-chip status-${result.status}`}>{result.status}</span></div>
    {'macro_stance' in result && <p>Macro stance: <b>{result.macro_stance}</b></p>}
    {'sentiment_summary' in result && <p>{result.sentiment_summary}</p>}
    {'key_findings' in result && result.key_findings.map((finding, index) => <p key={index}><b>{finding.finding}</b> ({finding.impact}): {finding.explanation}</p>)}
    <div className="review-block">{result.market_view.sector_views.map(view => <div key={view.sector}><span>{view.sector}</span><b>{view.stance} · {pct(Number(view.confidence_score) * 100)}</b></div>)}<div><span>OVERALL MARKET</span><b>{result.market_view.overall_stock_view.view} · {pct(Number(result.market_view.overall_stock_view.confidence_score) * 100)}</b></div></div>
    {result.warnings?.map((warning, index) => <p key={index}>Warning: {warning}</p>)}{citations(result.source_citations)}
  </div>;
}

export default function AnalysisPage() {
  const { run, ready } = useLatestRun();
  if (!ready) return <div className="dashboard-page" aria-busy="true" />;
  if (!run) return <div className="dashboard-page"><div className="page-heading"><div><div className="eyebrow eyebrow-dark">AGENT WORKSPACE</div><h1>Analysis &amp; recommendation<span className="gold-text">.</span></h1><p>Submit the questionnaire to view the recommendation and agent analysis.</p></div></div><div className="inspector-empty"><div className="inspector-icon"><Info size={22} /></div><h2>No recommendation yet</h2><p>Your latest questionnaire result will appear here, including any partial results if an agent fails.</p><Link href="/app/create" className="button button-dark">Start a questionnaire <ArrowUpRight size={15} /></Link></div></div>;

  const stepMap = new Map(run.steps.map(step => [step.step, step]));
  const stages = [['risk_profiler', run.risk_profile], ['macro', run.macro], ['sector', run.sector], ['debate', run.debate], ['portfolio_constructor', run.portfolio]] as const;
  const allSources = [...(run.macro?.source_citations ?? []), ...(run.sector?.source_citations ?? []), ...(run.debate?.source_citations ?? []), ...(run.portfolio?.source_citations ?? [])];
  const uniqueSources = [...new Map(allSources.map(source => [source.source_id, source])).values()];
  return <div className="dashboard-page">
    <div className="page-heading"><div><div className="eyebrow eyebrow-dark">AGENT WORKSPACE</div><h1>Analysis &amp; recommendation<span className="gold-text">.</span></h1><p>Run {run.metadata.run_id} · as of {run.as_of_date} · {run.metadata.universe_version ?? 'Universe version unavailable'}</p></div><span className={`status-chip status-${run.status === 'succeeded' ? 'complete' : 'failed'}`}>{run.status}</span></div>
    <div className="demo-notice"><span className="demo-pulse" /><b>RUN STATUS</b><span>{run.status === 'succeeded' ? 'Recommendation run completed.' : `Run failed${run.failed_step ? ` at ${names[run.failed_step] ?? run.failed_step}` : ''}.`}{run.error ? ` ${run.error}` : ''}</span></div>
    <div className="pipeline-list">{stages.map(([key, data], index) => {
      const step = stepMap.get(key);
      return <article className="pipeline-card" key={key}><div className="pipeline-step">0{index + 1}</div><div className="pipeline-body"><div className="pipeline-top"><div><h2>{names[key]}</h2><span>{step?.started_at ? `Started ${new Date(step.started_at).toLocaleString()}` : 'Time unavailable'}</span></div><span className={`status-chip status-${step?.status === 'succeeded' ? 'complete' : step?.status ?? 'pending'}`}>{step?.status ?? 'not run'}</span></div>
        {step?.error && <p role="alert">{step.error}</p>}{!step && <p>No result was returned for this stage.</p>}
        {key === 'risk_profiler' && run.risk_profile && <><p>{run.risk_profile.rationale}</p><div className="constraint-strip"><LockKeyhole size={14} /> {run.risk_profile.constraints.risk_level} · max equity {pct(Number(run.risk_profile.constraints.max_equity_pct))} · minimum cash {pct(Number(run.risk_profile.constraints.min_liquidity_pct))} · horizon {run.risk_profile.constraints.time_horizon}</div>{run.risk_profile.constraints.behavioral_flags?.map((flag, i) => <div className="constraint-strip" key={i}>{flag}</div>)}</>}
        {(key === 'macro' || key === 'sector') && data && <MarketAgent title={names[key]} result={data as MarketResult} />}
        {key === 'debate' && run.debate && <><p>{run.debate.debate_summary}</p><p>Outcome: {run.debate.winning_agent} · confidence {pct(Number(run.debate.confidence_score) * 100)} · {run.debate.arguments.length} arguments</p>{[1, 2, 3].map(round => { const args = run.debate!.arguments.filter(argument => argument.round_number === round); return args.length ? <div className="round" key={round}><span>ROUND 0{round}</span>{args.map(argument => <p key={argument.argument_id}><b>{argument.agent}{argument.topic ? ` · ${argument.topic}` : ''}{argument.stance ? ` · ${argument.stance}` : ''}:</b> {argument.claim} {argument.supporting_reason} {argument.reply_to_argument_id && <small>Reply to {argument.reply_to_argument_id}</small>}</p>)}</div> : null; })}{citations(run.debate.source_citations)}</>}
        {key === 'portfolio_constructor' && run.portfolio && <><p>{run.portfolio.debate_summary}</p><p>Capital: {fmtPKR(Number(run.portfolio.total_portfolio_value_pkr))} · confidence {pct(Number(run.portfolio.confidence_score) * 100)} · tie-breaker {run.portfolio.tie_breaker_triggered ? 'used' : 'not used'}</p><div className="table-wrap"><table><thead><tr><th>ASSET</th><th>SECTOR</th><th>WEIGHT</th><th>AMOUNT</th><th>REASON</th></tr></thead><tbody>{run.portfolio.allocations.map(allocation => <tr key={allocation.ticker}><td><b className="ticker-pill">{allocation.ticker}</b></td><td>{allocation.sector ?? 'Cash'}</td><td>{pct(Number(allocation.weight_pct))}</td><td>{fmtPKR(Number(allocation.amount_pkr))}</td><td className="rationale-cell">{allocation.rationale}</td></tr>)}</tbody></table></div>{run.portfolio.audit_trail.map(event => <p key={event.sequence}><b>{event.sequence}. {event.actor} · {event.step}:</b> {event.explanation}{event.source_citation_ids?.length ? ` [Sources: ${event.source_citation_ids.join(', ')}]` : ''}</p>)}{citations(run.portfolio.source_citations)}</>}
        {'warnings' in (data ?? {}) && ((data as MarketResult).warnings ?? []).map((warning, i) => <p key={i}>Warning: {warning}</p>)}
      </div></article>;
    })}</div>
    {uniqueSources.length > 0 && <div className="panel debate-preview"><div className="panel-head"><div><h2>Evidence and citations</h2><p>Sources returned by the agents in this run.</p></div></div>{citations(uniqueSources)}</div>}
    <p className="form-note"><Info size={16} /> Educational use only. This recommendation is informational and does not place trades.</p>
  </div>;
}
