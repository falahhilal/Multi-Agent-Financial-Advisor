import type { AllocationView, AgentView } from '@/types/ui';

export const allocation: AllocationView[] = [
  { ticker: 'HBL', name: 'Habib Bank Limited', sector: 'Commercial Banks', weight: 10, amount: 50000, rationale: 'Illustrative banking exposure within a diversified allocation.' },
  { ticker: 'FFC', name: 'Fauji Fertilizer Company', sector: 'Fertilizer', weight: 10, amount: 50000, rationale: 'Illustrative defensive sector exposure.' },
  { ticker: 'OGDC', name: 'Oil & Gas Development Company', sector: 'Oil & Gas Exploration', weight: 10, amount: 50000, rationale: 'Illustrative energy allocation.' },
  { ticker: 'LUCK', name: 'Lucky Cement Limited', sector: 'Cement', weight: 10, amount: 50000, rationale: 'Illustrative cyclical sector exposure.' },
  { ticker: 'SYS', name: 'Systems Limited', sector: 'Technology & Communication', weight: 10, amount: 50000, rationale: 'Illustrative technology exposure.' },
  { ticker: 'NML', name: 'Nishat Mills Limited', sector: 'Textile', weight: 10, amount: 50000, rationale: 'Illustrative textile exposure.' },
  { ticker: 'CASH', name: 'Cash / liquidity', sector: 'Liquidity', weight: 40, amount: 200000, rationale: 'Illustrative liquidity reserve; not an investment return.' }
];

export const agents: AgentView[] = [
  { name: 'Risk Profiler', role: 'Investor constraints', status: 'demo', detail: 'Applies deterministic risk rules to questionnaire answers. It is the only agent that receives the investor profile.' },
  { name: 'Macro Agent', role: 'Macroeconomic outlook', status: 'pending', detail: 'Planned to analyse SBP, World Bank, FRED and sourced macro evidence.' },
  { name: 'Sector Analyst', role: 'PSX sector research', status: 'demo', detail: 'A Groq-powered six-sector agent exists. The current demo script uses fictional company inputs, not live PSX recommendations.' },
  { name: 'Debate Facilitator', role: 'Evidence-based debate', status: 'pending', detail: 'Planned for up to three rounds between Macro and Sector outputs.' },
  { name: 'Portfolio Constructor', role: 'Final portfolio explanation', status: 'pending', detail: 'Planned to combine risk constraints and debate output; deterministic quant calculates weights and metrics.' }
];

export const sectorWeights = [
  { name: 'Commercial Banks', value: 10 }, { name: 'Fertilizer', value: 10 },
  { name: 'Oil & Gas', value: 10 }, { name: 'Cement', value: 10 },
  { name: 'Technology', value: 10 }, { name: 'Textile', value: 10 }, { name: 'Cash', value: 40 }
];

export const audit = [
  { actor: 'Risk Profiler', time: 'Step 01', title: 'Risk constraints prepared', detail: 'Questionnaire answers are assessed using deterministic rules. The resulting constraints become hard limits for portfolio construction.' },
  { actor: 'Macro Agent', time: 'Step 02', title: 'Macroeconomic retrieval', detail: 'Planned: sourced indicators and retrieved passages. No investor profile is passed to this agent.' },
  { actor: 'Sector Analyst', time: 'Step 03', title: 'Sector views prepared', detail: 'A working six-sector Groq agent is present in the repository. Current checked demo inputs are synthetic.' },
  { actor: 'Debate Facilitator', time: 'Step 04', title: 'Structured debate', detail: 'Planned: up to three rounds, argument references and a conservative deterministic tie-breaker.' },
  { actor: 'Quant / Constructor', time: 'Step 05', title: 'Allocation and explanation', detail: 'Planned: deterministic stock selection, weight calculation, constraints and audit entries.' }
];

export const fmtPKR = (value: number) => new Intl.NumberFormat('en-PK', { style: 'currency', currency: 'PKR', maximumFractionDigits: 0 }).format(value);
