import Link from 'next/link';
import { ArrowUpRight, LockKeyhole, Scale, Search, ShieldCheck, Swords, Wallet } from 'lucide-react';

const stages = [
  { icon: LockKeyhole, name: 'Risk Profiler', detail: 'Turns questionnaire answers into explicit risk, equity, liquidity and time-horizon constraints.' },
  { icon: Search, name: 'Macro Agent', detail: 'Reviews archived macroeconomic evidence and reports its market view with citations.' },
  { icon: Scale, name: 'Sector Analyst', detail: 'Analyses configured PSX sectors using archived market news and reports cited sector views.' },
  { icon: Swords, name: 'Debate Facilitator', detail: 'Compares the market views, records arguments and determines the debate outcome.' },
  { icon: Wallet, name: 'Portfolio Constructor', detail: 'Builds a new portfolio within the risk constraints and explains the resulting allocation.' },
];

export default function HowItWorksPage() {
  return <div className="dashboard-page">
    <div className="page-heading"><div><div className="eyebrow eyebrow-dark">METHODOLOGY</div><h1>How it works<span className="gold-text">.</span></h1><p>A five-stage research and recommendation flow.</p></div><Link href="/app/create" className="button button-dark">Start a questionnaire <ArrowUpRight size={15} /></Link></div>
    <div className="pipeline-list">{stages.map(({ icon: Icon, name, detail }, index) => <article className="pipeline-card" key={name}><div className="pipeline-step">0{index + 1}</div><div className="pipeline-body"><div className="pipeline-top"><h2><Icon size={17} /> {name}</h2></div><p>{detail}</p></div></article>)}</div>
    <div className="panel methodology-note"><ShieldCheck size={18} /><p>Market agents analyse market evidence without receiving the investor profile. The final output is educational analysis only; it does not place trades.</p></div>
  </div>;
}
