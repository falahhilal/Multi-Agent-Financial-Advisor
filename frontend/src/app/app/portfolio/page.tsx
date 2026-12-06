'use client';

import Link from 'next/link';
import { ArrowUpRight, Info } from 'lucide-react';
import { fmtPKR } from '@/lib/demo-data';
import { useLatestRun } from '@/lib/run-store';

const percent = (value: number) => `${value.toFixed(2)}%`;

export default function PortfolioPage() {
  const { run, ready } = useLatestRun();
  if (!ready) return <div className="dashboard-page" aria-busy="true"/>;
  const portfolio = run?.portfolio;
  const allocations = portfolio?.allocations ?? [];
  const equity = allocations.filter((asset) => asset.ticker !== 'CASH').reduce((sum, asset) => sum + Number(asset.weight_pct), 0);
  const cash = allocations.filter((asset) => asset.ticker === 'CASH').reduce((sum, asset) => sum + Number(asset.weight_pct), 0);
  const risk = portfolio?.constraints_applied ?? run?.risk_profile?.constraints;

  return <div className="dashboard-page">
    <div className="page-heading"><div><div className="eyebrow eyebrow-dark">PORTFOLIO VIEW</div><h1>Portfolio overview<span className="gold-text">.</span></h1><p>Allocation from the latest recommendation.</p></div><Link href="/app/create" className="button button-dark">New analysis <ArrowUpRight size={15}/></Link></div>
    {!run ? <div className="inspector-empty"><div className="inspector-icon"><Info size={22}/></div><h2>No recommendation yet</h2><p>Complete the questionnaire to see the assets, weights and amounts selected for your portfolio.</p></div> : !portfolio ? <div className="inspector-empty"><div className="inspector-icon"><Info size={22}/></div><h2>No portfolio output in this run</h2><p>{run.error ?? 'The latest run did not return a portfolio allocation.'}</p></div> : <>
      <div className="portfolio-summary-grid">
        <div className="panel summary-tile"><span>Total capital</span><strong>{fmtPKR(Number(portfolio.total_portfolio_value_pkr))}</strong><small>As of {run.as_of_date}</small></div>
        <div className="panel summary-tile"><span>Equity allocation</span><strong>{percent(equity)}</strong><small>Sum of returned non-cash weights</small></div>
        <div className="panel summary-tile"><span>Cash allocation</span><strong>{percent(cash)}</strong><small>From the returned CASH line</small></div>
        <div className="panel summary-tile"><span>Risk profile</span><strong className="capitalize">{risk?.risk_level ?? 'Not available'}</strong><small>{risk ? `${risk.time_horizon} horizon · max equity ${percent(Number(risk.max_equity_pct))}` : 'No constraints returned'}</small></div>
      </div>
      <div className="panel table-panel"><div className="panel-head"><div><h2>Allocation breakdown</h2><p>Selected assets and weights from the Portfolio Constructor</p></div></div>
        {allocations.length ? <div className="table-wrap"><table><thead><tr><th>ASSET</th><th>SECTOR</th><th>WEIGHT</th><th>AMOUNT</th><th>RATIONALE</th></tr></thead><tbody>{allocations.map((asset, index) => <tr key={`${asset.ticker}-${index}`}>
          <td><b className="ticker-pill">{asset.ticker}</b></td><td>{asset.sector ?? 'Cash'}</td><td><b>{percent(Number(asset.weight_pct))}</b></td><td>{fmtPKR(Number(asset.amount_pkr))}</td><td className="rationale-cell">{asset.rationale}</td>
        </tr>)}</tbody></table></div> : <div className="run-empty-inline">This run returned no allocation lines.</div>}
      </div>
      {portfolio.warnings?.map((warning, index) => <p className="form-note" key={index}>{warning}</p>)}
    </>}
  </div>;
}
