'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { ArrowLeft, ArrowRight } from 'lucide-react';
import { apiRequest } from '@/lib/api';
import { clearLatestRun, saveLatestRun, type RunResult } from '@/lib/run-store';

const localDate = () => {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
};

export default function CreatePortfolioPage() {
  const router = useRouter();
  const [step, setStep] = useState(1);
  const [amount, setAmount] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [answers, setAnswers] = useState({
    risk_tolerance: 'medium', time_horizon: 'medium', investment_goal: 'balanced_growth',
    investment_experience: 'beginner', maximum_acceptable_loss_pct: '15',
    liquidity_need: 'medium', reaction_to_20pct_loss: 'hold'
  });
  const setAnswer = (key: keyof typeof answers, value: string) => setAnswers((current) => ({ ...current, [key]: value }));
  const capital = Number(amount);
  const lossLimit = Number(answers.maximum_acceptable_loss_pct);
  const validSubmission = Number.isFinite(capital) && capital > 0 && Number.isFinite(lossLimit) && lossLimit >= 0 && lossLimit <= 100;
  const validProfile = Number.isFinite(lossLimit) && lossLimit >= 0 && lossLimit <= 100;

  const submit = async () => {
    if (!validSubmission || loading) return;
    setLoading(true);
    setError('');
    clearLatestRun();
    try {
      const run = await apiRequest<RunResult>('/api/v1/runs', {
        method: 'POST',
        body: JSON.stringify({
          as_of_date: localDate(),
          questionnaire: {
            ...answers,
            maximum_acceptable_loss_pct: lossLimit,
            portfolio_mode: 'new',
            investable_capital_pkr: capital,
            existing_holdings: []
          }
        })
      });
      saveLatestRun(run);
      router.push('/app/analysis');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The recommendation could not be completed. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  return <div className="form-page">
    <div className="page-heading compact-heading">
      <div><div className="eyebrow eyebrow-dark">PORTFOLIO SETUP</div><h1>Let&apos;s start with you.</h1><p>A few details help establish the right investment boundaries.</p></div>
      <Link href="/app" className="back-link"><ArrowLeft size={15}/> Back to overview</Link>
    </div>
    <div className="form-layout">
      <aside className="form-progress"><div className="progress-title">YOUR SETUP</div>{[
        { n: 1, t: 'Portfolio type', d: 'New portfolio' }, { n: 2, t: 'Investor profile', d: 'Goals and risk comfort' },
        { n: 3, t: 'Investment details', d: 'Capital amount' }, { n: 4, t: 'Review', d: 'Confirm your answers' }
      ].map((item) => <div className={`progress-step ${step === item.n ? 'current' : ''} ${step > item.n ? 'done' : ''}`} key={item.n}>
        <span className="progress-num">{step > item.n ? '✓' : `0${item.n}`}</span><div><b>{item.t}</b><small>{item.d}</small></div>
      </div>)}</aside>
      <section className="form-card">
        <div className="form-card-top"><span>STEP 0{step} OF 04</span><span>{Math.round(step / 4 * 100)}% COMPLETE</span></div>
        <div className="progress-track"><i style={{ width: `${step / 4 * 100}%` }}/></div>
        {step === 1 && <>
          <div className="form-section-title"><h2>Build a new portfolio.</h2><p>Start with your goals and investment boundaries.</p></div>
          <div className="mode-options mode-options-single"><article className="mode-option selected"><span className="mode-icon">＋</span><b>Build a new portfolio</b><small>Create an allocation from the configured PSX research universe.</small></article></div>
        </>}
        {step === 2 && <>
          <div className="form-section-title"><h2>Understand your investment profile.</h2><p>Answer based on your own circumstances.</p></div>
          <div className="question-grid">
            <label className="field"><span>How comfortable are you with investment risk?</span><select value={answers.risk_tolerance} onChange={(event) => setAnswer('risk_tolerance', event.target.value)}><option value="low">Low - I prefer stability</option><option value="medium">Medium - I can accept some volatility</option><option value="high">High - I can accept significant volatility</option></select></label>
            <label className="field"><span>How long can you keep this money invested?</span><select value={answers.time_horizon} onChange={(event) => setAnswer('time_horizon', event.target.value)}><option value="short">Short - under 1 year</option><option value="medium">Medium - 1 to 5 years</option><option value="long">Long - over 5 years</option></select></label>
            <label className="field"><span>What is your primary investment goal?</span><select value={answers.investment_goal} onChange={(event) => setAnswer('investment_goal', event.target.value)}><option value="capital_preservation">Capital preservation</option><option value="income">Income</option><option value="balanced_growth">Balanced growth</option><option value="capital_growth">Capital growth</option></select></label>
            <label className="field"><span>How would you describe your investing experience?</span><select value={answers.investment_experience} onChange={(event) => setAnswer('investment_experience', event.target.value)}><option value="beginner">Beginner</option><option value="intermediate">Intermediate</option><option value="experienced">Experienced</option></select></label>
            <label className="field"><span>Maximum loss you could financially tolerate (%)</span><input type="number" min="0" max="100" value={answers.maximum_acceptable_loss_pct} aria-invalid={!validProfile} onChange={(event) => setAnswer('maximum_acceptable_loss_pct', event.target.value)}/>{!validProfile && <small role="alert">Enter a percentage from 0 to 100.</small>}</label>
            <label className="field"><span>How much access to this money might you need?</span><select value={answers.liquidity_need} onChange={(event) => setAnswer('liquidity_need', event.target.value)}><option value="low">Low - I can leave it invested</option><option value="medium">Medium - I may need some access</option><option value="high">High - I may need it soon</option></select></label>
            <label className="field full-field"><span>If your portfolio fell by 20%, what would you most likely do?</span><select value={answers.reaction_to_20pct_loss} onChange={(event) => setAnswer('reaction_to_20pct_loss', event.target.value)}><option value="sell_all">Sell everything</option><option value="sell_some">Sell some holdings</option><option value="hold">Hold and wait</option><option value="buy_more">Consider buying more</option></select></label>
          </div>
        </>}
        {step === 3 && <>
          <div className="form-section-title"><h2>How much would you like to invest?</h2><p>Enter the amount you are considering for this new portfolio.</p></div>
          <label className="field capital-field"><span>Investable capital (PKR)</span><div className="currency-input"><span>PKR</span><input type="number" min="1" value={amount} onChange={(event) => setAmount(event.target.value)} aria-invalid={amount !== '' && (!Number.isFinite(capital) || capital <= 0)}/></div></label>
        </>}
        {step === 4 && <>
          <div className="form-section-title"><h2>Review your details.</h2><p>Check your answers before sending them for analysis.</p></div>
          <div className="review-block">
            <div><span>PORTFOLIO TYPE</span><b>New portfolio</b></div><div><span>INVESTABLE CAPITAL</span><b>{validSubmission ? `PKR ${capital.toLocaleString('en-PK')}` : 'Enter a valid amount'}</b></div>
            <div><span>RISK TOLERANCE</span><b>{answers.risk_tolerance}</b></div><div><span>TIME HORIZON</span><b>{answers.time_horizon}</b></div>
            <div><span>GOAL</span><b>{answers.investment_goal.replaceAll('_', ' ')}</b></div><div><span>EXPERIENCE</span><b>{answers.investment_experience}</b></div>
          </div>
          {error && <div className="form-note" role="alert">{error}</div>}
        </>}
        <div className="form-actions">
          {step > 1 ? <button className="button button-outline" onClick={() => setStep((current) => current - 1)} disabled={loading}><ArrowLeft size={15}/> Back</button> : <span/>}
          {step < 4 ? <button className="button button-dark" onClick={() => setStep((current) => current + 1)} disabled={loading || (step === 2 && !validProfile)}>Continue <ArrowRight size={15}/></button> : <button className="button button-dark" onClick={submit} disabled={loading || !validSubmission}>{loading ? 'Running recommendation…' : 'Generate recommendation'} <ArrowRight size={15}/></button>}
        </div>
      </section>
    </div>
  </div>;
}
