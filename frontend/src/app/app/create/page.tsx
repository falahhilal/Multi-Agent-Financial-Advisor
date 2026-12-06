'use client';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { ArrowLeft, ArrowRight, Info } from 'lucide-react';
import { apiRequest, isDemoMode } from '@/lib/api';
import type { components } from '@/types/api.generated';

type RunResult = components['schemas']['RunResult'];

const localDate = () => {
 const date = new Date();
 return `${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}-${String(date.getDate()).padStart(2,'0')}`;
};

export default function CreatePortfolioPage() {
 const router = useRouter();
 const [step,setStep] = useState(1); const [amount,setAmount] = useState('500000');
 const [loading,setLoading] = useState(false); const [error,setError] = useState('');
 const [answers,setAnswers] = useState({risk_tolerance:'medium',time_horizon:'medium',investment_goal:'balanced_growth',investment_experience:'beginner',maximum_acceptable_loss_pct:'15',liquidity_need:'medium',reaction_to_20pct_loss:'hold'});
 const setAnswer = (key:string,value:string) => setAnswers(a=>({...a,[key]:value}));
 const submit = async () => {
  setLoading(true); setError('');
  try {
   const run = await apiRequest<RunResult>('/api/v1/runs', { method:'POST', body:JSON.stringify({as_of_date:localDate(),questionnaire:{...answers,maximum_acceptable_loss_pct:Number(answers.maximum_acceptable_loss_pct),portfolio_mode:'new',investable_capital_pkr:Number(amount),existing_holdings:[]}}) });
   sessionStorage.setItem('psx-advisor-run',JSON.stringify(run));
   router.push('/app/analysis');
  } catch (e) { setError(e instanceof Error ? e.message : 'The recommendation request failed. Please try again.'); }
  finally { setLoading(false); }
 };
 return <div className="form-page"><div className="page-heading compact-heading"><div><div className="eyebrow eyebrow-dark">PORTFOLIO SETUP</div><h1>Let&apos;s start with you.</h1><p>A few details help establish the right investment boundaries.</p></div><Link href="/app" className="back-link"><ArrowLeft size={15}/> Back to overview</Link></div>
 <div className="form-layout"><aside className="form-progress"><div className="progress-title">YOUR SETUP</div>{[{n:1,t:'Portfolio type',d:'New or rebalance'},{n:2,t:'Investor profile',d:'Goals and risk comfort'},{n:3,t:'Investment details',d:'Capital amount'},{n:4,t:'Review',d:'Confirm your answers'}].map(s=><div className={`progress-step ${step===s.n?'current':''} ${step>s.n?'done':''}`} key={s.n}><span className="progress-num">{step>s.n?'✓':`0${s.n}`}</span><div><b>{s.t}</b><small>{s.d}</small></div></div>)}</aside>
 <section className="form-card"><div className="form-card-top"><span>STEP 0{step} OF 04</span><span>{Math.round(step/4*100)}% COMPLETE</span></div><div className="progress-track"><i style={{width:`${step/4*100}%`}}/></div>
 {step===1&&<><div className="form-section-title"><h2>What would you like to do?</h2><p>Choose how you want to approach your PSX investments.</p></div><div className="mode-options"><div className="mode-option selected"><span className="mode-icon">＋</span><b>Build a new portfolio</b><small>Start with an investment amount and create a diversified allocation.</small><i>Available for FYP1</i></div><div className="mode-option" aria-disabled="true"><span className="mode-icon">↗</span><b>Rebalance existing holdings</b><small>Rebalancing is unavailable in FYP1.</small><i>Unavailable</i></div></div></>}
 {step===2&&<><div className="form-section-title"><h2>Understand your investment profile.</h2><p>Answer based on your own circumstances. There are no right or wrong answers.</p></div><div className="question-grid">
 <label className="field"><span>How comfortable are you with investment risk?</span><select value={answers.risk_tolerance} onChange={e=>setAnswer('risk_tolerance',e.target.value)}><option value="low">Low - I prefer stability</option><option value="medium">Medium - I can accept some volatility</option><option value="high">High - I can accept significant volatility</option></select></label>
 <label className="field"><span>How long can you keep this money invested?</span><select value={answers.time_horizon} onChange={e=>setAnswer('time_horizon',e.target.value)}><option value="short">Short - under 1 year</option><option value="medium">Medium - 1 to 5 years</option><option value="long">Long - over 5 years</option></select></label>
 <label className="field"><span>What is your primary investment goal?</span><select value={answers.investment_goal} onChange={e=>setAnswer('investment_goal',e.target.value)}><option value="capital_preservation">Capital preservation</option><option value="income">Income</option><option value="balanced_growth">Balanced growth</option><option value="capital_growth">Capital growth</option></select></label>
 <label className="field"><span>How would you describe your investing experience?</span><select value={answers.investment_experience} onChange={e=>setAnswer('investment_experience',e.target.value)}><option value="beginner">Beginner</option><option value="intermediate">Intermediate</option><option value="experienced">Experienced</option></select></label>
 <label className="field"><span>Maximum loss you could financially tolerate (%)</span><input type="number" min="0" max="100" value={answers.maximum_acceptable_loss_pct} onChange={e=>setAnswer('maximum_acceptable_loss_pct',e.target.value)}/></label>
 <label className="field"><span>How much access to this money might you need?</span><select value={answers.liquidity_need} onChange={e=>setAnswer('liquidity_need',e.target.value)}><option value="low">Low - I can leave it invested</option><option value="medium">Medium - I may need some access</option><option value="high">High - I may need it soon</option></select></label>
 <label className="field full-field"><span>If your portfolio fell by 20%, what would you most likely do?</span><select value={answers.reaction_to_20pct_loss} onChange={e=>setAnswer('reaction_to_20pct_loss',e.target.value)}><option value="sell_all">Sell everything</option><option value="sell_some">Sell some holdings</option><option value="hold">Hold and wait</option><option value="buy_more">Consider buying more</option></select></label>
 </div><div className="form-note"><Info size={16}/><span>Your questionnaire is used by the Risk Profiler only. Macro and Sector agents do not receive your personal answers.</span></div></>}
 {step===3&&<><div className="form-section-title"><h2>How much would you like to invest?</h2><p>Enter the amount you are considering investing in your new portfolio.</p></div><label className="field capital-field"><span>Investable capital (PKR)</span><div className="currency-input"><span>PKR</span><input type="number" min="1" value={amount} onChange={e=>setAmount(e.target.value)}/></div><small>Enter the amount you can invest. Keep emergency savings separate.</small></label></>}
 {step===4&&<><div className="form-section-title"><h2>Review your details.</h2><p>Check your answers before sending them to the recommendation pipeline.</p></div><div className="review-block"><div><span>PORTFOLIO TYPE</span><b>New portfolio</b></div><div><span>INVESTABLE CAPITAL</span><b>PKR {Number(amount||0).toLocaleString('en-PK')}</b></div><div><span>RISK TOLERANCE</span><b>{answers.risk_tolerance}</b></div><div><span>TIME HORIZON</span><b>{answers.time_horizon}</b></div><div><span>GOAL</span><b>{answers.investment_goal.replaceAll('_',' ')}</b></div><div><span>EXPERIENCE</span><b>{answers.investment_experience}</b></div></div>{isDemoMode&&<div className="form-note"><Info size={16}/><span>Live recommendations are disabled in demo mode. Set NEXT_PUBLIC_DEMO_MODE=false and configure NEXT_PUBLIC_API_BASE_URL to connect to FastAPI.</span></div>}{error&&<div className="form-note" role="alert"><Info size={16}/><span>{error}</span></div>}</>}
 <div className="form-actions">{step>1?<button className="button button-outline" onClick={()=>setStep(s=>s-1)} disabled={loading}><ArrowLeft size={15}/> Back</button>:<span/>}{step<4?<button className="button button-dark" onClick={()=>setStep(s=>s+1)}>Continue <ArrowRight size={15}/></button>:<button className="button button-dark" onClick={submit} disabled={loading||isDemoMode||!Number.isFinite(Number(amount))||Number(amount)<=0||Number(answers.maximum_acceptable_loss_pct)<0||Number(answers.maximum_acceptable_loss_pct)>100}>{loading?'Running recommendation…':'Generate recommendation'} <ArrowRight size={15}/></button>}</div>
 </section></div></div>;
}
