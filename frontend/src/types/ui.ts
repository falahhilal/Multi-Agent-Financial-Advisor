export type PortfolioMode = 'new' | 'rebalance';
export type RiskLevel = 'conservative' | 'moderate' | 'aggressive';
export type AppNavItem = { label: string; href: string; icon: string };

// UI-only view models. Backend contract types should be generated from FastAPI
// OpenAPI once the API is implemented; see FRONTEND_SPEC.md.
export type AllocationView = { ticker: string; name: string; sector: string; weight: number; amount: number; rationale: string };
export type AgentView = { name: string; role: string; status: 'complete' | 'pending' | 'demo'; detail: string };
