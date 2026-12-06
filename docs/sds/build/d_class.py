"""Section 5.2: UML class diagrams, split by package to stay inside the 7-class budget."""

from sdskit import UML_DEFS, Diagram, uclass, uml_legend_items, urel

UML_NOTE = ("Attributes and operations are abridged to the members that matter for the design; "
            "private helpers (leading underscore functions) are omitted.")


def _uml(d: Diagram) -> Diagram:
    d.extra_defs.append(UML_DEFS)
    d.legend(uml_legend_items())
    return d


def d05() -> Diagram:
    d = _uml(Diagram(
        "class-orchestration", 1280, 720,
        "Class diagram: pipeline orchestration",
        "The Pipeline value object and its three step groups, the market-side view, and the two modules "
        "that build and run a pipeline.",
        "SDS §5.2 · UML class diagram",
        subtitle="The pipeline holds step callables, not agent objects. build_pipeline binds each agent's "
                 "run method into these slots; run_pipeline only calls them, in a fixed order.",
        caption="Figure 5.2 — Orchestration classes (backend/app/orchestration). The investor side is sealed "
                "by investor.seal_request into two zero-argument callables, so the questionnaire never "
                "passes through the pipeline. MarketAgentView carries only as_of_date (CLAUDE.md Rule 1). "
                + UML_NOTE,
        status="Status: implemented. All three step dataclasses are frozen.",
        evidence=["backend/app/orchestration/state.py", "backend/app/orchestration/pipeline.py",
                  "backend/app/orchestration/composition.py", "backend/app/orchestration/investor.py"],
    ))
    urel(d, [(340, 150), (490, 150)], "depend", label="creates")
    urel(d, [(940, 150), (790, 150)], "depend", label="runs")
    urel(d, [(560, 208), (560, 300), (210, 300), (210, 380)], "compose", mult_b="1", label="investor",
         label_seg=1)
    urel(d, [(640, 208), (640, 380)], "compose", mult_b="1", label="market", side="right")
    urel(d, [(720, 208), (720, 300), (1070, 300), (1070, 380)], "compose", mult_b="1",
         label="constructor", label_seg=1)
    urel(d, [(640, 506), (640, 560)], "depend", label="reads", side="right")
    uclass(d, 40, 96, 300, "composition", stereo="module",
           ops=["+ build_pipeline(as_of_date,", "    questionnaire): Pipeline"])
    uclass(d, 490, 96, 300, "Pipeline", stereo="dataclass", focal=True,
           attrs=["+ investor: InvestorSteps", "+ market: MarketSteps", "+ constructor: ConstructorStep",
                  "+ component_versions: dict[str, str]"])
    uclass(d, 940, 96, 300, "pipeline", stereo="module",
           ops=["+ run_pipeline(pipeline, as_of_date,", "    on_event, run_id): RunResult",
                "+ git_sha(): str | None"])
    uclass(d, 40, 380, 340, "InvestorSteps", stereo="dataclass",
           attrs=["+ profile: () → RiskProfilerOutput", "+ build_context: () →",
                  "    PortfolioBuildContext"])
    uclass(d, 440, 380, 400, "MarketSteps", stereo="dataclass",
           attrs=["+ macro_input: (view) → MacroAgentInput", "+ sector_input: (view) → SectorAgentInput",
                  "+ macro: (MacroAgentInput) → MacroAgentOutput",
                  "+ sector: (SectorAgentInput) → SectorAgentOutput",
                  "+ debate: (DebateInput) → DebateOutput"])
    uclass(d, 900, 380, 340, "ConstructorStep", stereo="dataclass",
           attrs=["+ run: (PortfolioConstructorInput,", "    PortfolioBuildContext)",
                  "    → PortfolioConstructorOutput"])
    uclass(d, 490, 560, 300, "MarketAgentView", stereo="pydantic", attrs=["+ as_of_date: date"])
    return d


def d05b() -> Diagram:
    d = _uml(Diagram(
        "class-agents", 1280, 760,
        "Class diagram: agents",
        "The four LLM agent classes, the structured chat-model interface they depend on, the claim registry "
        "the Macro Agent writes to, and the rule-based Risk Profiler module.",
        "SDS §5.2b · UML class diagram",
        subtitle="Each LLM agent receives its chat model by injection; from_groq_env builds a ChatOpenAI "
                 "client pointed at Groq. The Risk Profiler is a module of pure functions with no model.",
        caption="Figure 5.2b — Agent classes (backend/app/agents). Each agent module declares its own, "
                "structurally identical StructuredChatModel Protocol; one is drawn. Only the Macro Agent "
                "holds a ClaimRegistry: it is the only agent whose output passes through claim "
                "enforcement. The Portfolio Constructor gets its numbers from app/quant (Figure 5.2 and "
                "§6), never from the model. " + UML_NOTE,
        status="Status: implemented. run() also has a rebalance branch (constraint solver, no LLM call); the "
               "API and build_pipeline reject rebalance, so only scripts/run_rebalance_check.py reaches it.",
        evidence=["backend/app/agents/macro.py", "backend/app/agents/sector.py", "backend/app/agents/debate.py",
                  "backend/app/agents/portfolio_constructor.py", "backend/app/agents/risk_profiler.py",
                  "backend/app/grounding/registry.py"],
    ))
    urel(d, [(176, 300), (176, 131), (490, 131)], "depend", label="uses", label_seg=1)
    urel(d, [(560, 300), (560, 166)], "depend")
    urel(d, [(720, 300), (720, 166)], "depend")
    urel(d, [(1100, 300), (1100, 131), (790, 131)], "depend", label="uses", label_seg=1)
    urel(d, [(176, 482), (176, 560)], "aggregate", mult_b="1", label="registry", side="right")
    uclass(d, 490, 96, 300, "StructuredChatModel", stereo="interface",
           ops=["+ with_structured_output(schema)"])
    uclass(d, 32, 300, 288, "MacroAgent", focal=True,
           attrs=["- _model: Runnable[MacroDraft]", "- _template: str  (macro_v2)", "- _now: () → datetime",
                  "+ model_id: str", "+ enforcement_mode: block|log_only", "+ registry: ClaimRegistry",
                  "+ last_enforcement: Result | None"],
           ops=["+ from_groq_env(now): MacroAgent", "+ run(MacroAgentInput): Output"])
    uclass(d, 344, 300, 280, "SectorAnalysisAgent",
           attrs=["- _model: Runnable[Draft]"],
           ops=["+ from_groq_env(): Self", "+ run(SectorAgentInput): Output"])
    uclass(d, 648, 300, 280, "DebateAgent",
           attrs=["- _model: Runnable[DraftRound]", "- _template: str"],
           ops=["+ from_groq_env(): Self", "+ run(DebateInput): DebateOutput"])
    uclass(d, 952, 300, 296, "PortfolioConstructor",
           attrs=["- _model: Runnable[Prose]", "- _now: () → datetime", "- _model_id: str",
                  "- _universe: Universe", "- _params: AllocationParams", "- _price_lookup: fn | None",
                  "- _template: str"],
           ops=["+ from_groq_env(now, price_lookup)", "+ run(input, context): Output"])
    uclass(d, 32, 560, 288, "ClaimRegistry",
           attrs=["- _records: list[ClaimRecord]", "- _violations: list"],
           ops=["+ append(record)", "+ records(): tuple", "+ write_jsonl(path): int"])
    uclass(d, 344, 560, 280, "risk_profiler", stereo="module",
           attrs=["+ LIMITS: dict[RiskLevel, Limits]"],
           ops=["+ assess(q): Assessment", "+ run(RiskProfilerInput): Output"])
    return d


def d05c() -> Diagram:
    d = _uml(Diagram(
        "class-api", 1280, 760,
        "Class diagram: API layer",
        "The FastAPI application factory, the routes module, the request models with their validation, "
        "and the response models of the two endpoints.",
        "SDS §5.2c · UML class diagram",
        subtitle="Two endpoints under /api/v1. create_run validates the request, asks the registered "
                 "PipelineFactory for a pipeline and returns the full RunResult synchronously.",
        caption="Figure 5.2c — API classes (backend/app/api, backend/app/main.py). main.app is created with "
                "build_pipeline as its PipelineFactory. The route returns 501 for portfolio_mode "
                "\"rebalance\" and 503 when no factory is registered or the factory raises; validation "
                "errors are FastAPI's 422. RunResult's nested models are in Figure 5.1d. " + UML_NOTE,
        status="Status: implemented. No authentication, persistence or streaming (SSE) endpoint exists.",
        evidence=["backend/app/main.py", "backend/app/api/routes.py", "backend/app/api/schemas.py",
                  "backend/app/schemas/run.py"],
    ))
    urel(d, [(300, 150), (380, 150)], "depend", label="includes")
    urel(d, [(800, 150), (880, 150)], "depend", label="returns")
    urel(d, [(420, 220), (420, 300), (170, 300), (170, 400)], "depend", label="returns", label_seg=1)
    urel(d, [(520, 220), (520, 400)], "depend", label="accepts", side="right")
    urel(d, [(660, 440), (720, 440)], "compose", mult_b="1")
    urel(d, [(720, 600), (660, 600)], "compose", mult_b="0..*")
    uclass(d, 40, 96, 260, "main", stereo="module",
           attrs=["+ app = create_app(build_pipeline)"], ops=["+ create_app(factory): FastAPI"])
    uclass(d, 380, 96, 420, "routes", stereo="module", focal=True,
           attrs=["+ PipelineFactory = (date, Questionnaire)", "    → Pipeline"],
           ops=["+ health(request): HealthResponse", "+ create_run(payload, request): RunResult"])
    uclass(d, 880, 96, 360, "RunResult", stereo="pydantic",
           attrs=["+ schema_version: str = \"1.0\"", "+ status: succeeded | failed", "+ as_of_date: date",
                  "+ metadata: RunMetadata", "+ steps: list[StepRecord]", "+ risk_profile: Output | None",
                  "+ macro, sector: Output | None", "+ debate: DebateOutput | None",
                  "+ portfolio: Output | None", "+ failed_step: StepName | None", "+ error: str | None"])
    uclass(d, 40, 400, 260, "HealthResponse", stereo="pydantic",
           attrs=["+ status: ready | degraded", "+ service: str", "+ pipeline_configured: bool"])
    uclass(d, 360, 400, 300, "CreateRunRequest", stereo="pydantic",
           attrs=["+ as_of_date: date = utc today", "+ questionnaire"])
    uclass(d, 720, 400, 400, "QuestionnaireRequest", stereo="pydantic",
           attrs=["+ risk_tolerance: low | medium | high", "+ time_horizon: short | medium | long",
                  "+ investment_goal: 4 values", "+ investment_experience: 3 values",
                  "+ maximum_acceptable_loss_pct: 0..100", "+ liquidity_need: low | medium | high",
                  "+ reaction_to_20pct_loss: 4 values", "+ portfolio_mode: new | rebalance",
                  "+ investable_capital_pkr: ≥ 0", "+ existing_holdings: list"],
           ops=["+ validate_portfolio_details()"])
    uclass(d, 360, 560, 300, "ExistingHoldingRequest", stereo="pydantic",
           attrs=["+ ticker: str", "+ quantity: Decimal > 0", "+ average_purchase_price_pkr",
                  "+ must_keep: bool = False"])
    return d




