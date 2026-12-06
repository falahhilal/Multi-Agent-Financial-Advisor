"""Section 5.2: UML class diagrams, split by package to stay inside the 7-class budget."""

from sdskit import Diagram, uclass, urel

UML_NOTE = ("Attributes and operations are abridged to the members that matter for the design; "
            "private helpers (leading underscore functions) are omitted.")


def _uml(d: Diagram) -> Diagram:
    """UML notation is standard, so no legend; the kit already defines the UML markers."""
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
    d.width, d.height = 944, 484
    urel(d, [(236, 60), (306, 60)], "depend", label="creates")
    urel(d, [(646, 60), (576, 60)], "depend", label="runs")
    urel(d, [(340, 135), (340, 172), (144, 172), (144, 210)], "compose", mult_b="1", label="investor",
         label_seg=1)
    urel(d, [(460, 135), (460, 210)], "compose", mult_b="1", label="market", side="right")
    urel(d, [(540, 135), (540, 172), (800, 172), (800, 210)], "compose", mult_b="1",
         label="constructor", label_seg=1)
    urel(d, [(472, 346), (472, 400)], "depend", label="reads", side="right")
    uclass(d, 16, 16, 220, "composition", stereo="module",
           ops=["+ build_pipeline(as_of_date,", "    questionnaire): Pipeline"])
    uclass(d, 306, 16, 270, "Pipeline", stereo="dataclass", focal=True,
           attrs=["+ investor: InvestorSteps", "+ market: MarketSteps", "+ constructor: ConstructorStep",
                  "+ component_versions: dict[str, str]"])
    uclass(d, 646, 16, 270, "pipeline", stereo="module",
           ops=["+ run_pipeline(pipeline, as_of_date,", "    on_event, run_id): RunResult",
                "+ git_sha(): str | None"])
    uclass(d, 16, 210, 256, "InvestorSteps", stereo="dataclass",
           attrs=["+ profile: () → RiskProfilerOutput", "+ build_context: () →",
                  "    PortfolioBuildContext"])
    uclass(d, 296, 210, 352, "MarketSteps", stereo="dataclass",
           attrs=["+ macro_input: (view) → MacroAgentInput", "+ sector_input: (view) → SectorAgentInput",
                  "+ macro: (MacroAgentInput) → MacroAgentOutput",
                  "+ sector: (SectorAgentInput) → SectorAgentOutput",
                  "+ debate: (DebateInput) → DebateOutput"])
    uclass(d, 672, 210, 256, "ConstructorStep", stereo="dataclass",
           attrs=["+ run: (PortfolioConstructorInput,", "    PortfolioBuildContext)",
                  "    → PortfolioConstructorOutput"])
    uclass(d, 382, 400, 180, "MarketAgentView", stereo="pydantic", attrs=["+ as_of_date: date"])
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
    d.width, d.height = 914, 412
    urel(d, [(272, 54), (332, 54)], "depend", label="uses")
    urel(d, [(457, 150), (457, 92)], "depend")
    urel(d, [(577, 336), (612, 336), (612, 72), (582, 72)], "depend")
    urel(d, [(642, 40), (582, 40)], "depend", label="uses")
    urel(d, [(144, 213), (144, 264)], "aggregate", mult_b="1", label="registry", side="left")
    uclass(d, 332, 16, 250, "StructuredChatModel", stereo="interface",
           ops=["+ with_structured_output(schema)"])
    uclass(d, 16, 16, 256, "MacroAgent", focal=True,
           attrs=["- _model: Runnable[MacroDraft]", "- _template: str  (macro_v2)", "- _now: () → datetime",
                  "+ model_id: str", "+ enforcement_mode: block|log_only", "+ registry: ClaimRegistry",
                  "+ last_enforcement: Result | None"],
           ops=["+ from_groq_env(now): MacroAgent", "+ run(MacroAgentInput): Output"])
    uclass(d, 339, 150, 236, "SectorAnalysisAgent",
           attrs=["- _model: Runnable[Draft]"],
           ops=["+ from_groq_env(): Self", "+ run(SectorAgentInput): Output"])
    uclass(d, 337, 280, 240, "DebateAgent",
           attrs=["- _model: Runnable[DraftRound]", "- _template: str"],
           ops=["+ from_groq_env(): Self", "+ run(DebateInput): DebateOutput"])
    uclass(d, 642, 16, 256, "PortfolioConstructor",
           attrs=["- _model: Runnable[Prose]", "- _now: () → datetime", "- _model_id: str",
                  "- _universe: Universe", "- _params: AllocationParams", "- _price_lookup: fn | None",
                  "- _template: str"],
           ops=["+ from_groq_env(now, price_lookup)", "+ run(input, context): Output"])
    uclass(d, 16, 264, 256, "ClaimRegistry",
           attrs=["- _records: list[ClaimRecord]", "- _violations: list"],
           ops=["+ append(record)", "+ records(): tuple", "+ write_jsonl(path): int"])
    uclass(d, 642, 264, 256, "risk_profiler", stereo="module",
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
    d.width, d.height = 948, 456
    urel(d, [(272, 60), (336, 60)], "depend", label="includes")
    urel(d, [(640, 60), (704, 60)], "depend", label="returns")
    urel(d, [(360, 143), (360, 166), (131, 166), (131, 190)], "depend", label="returns", label_seg=1)
    urel(d, [(488, 143), (488, 190)], "depend", label="accepts", side="right")
    urel(d, [(603, 232), (651, 232)], "compose", mult_b="1")
    urel(d, [(651, 380), (596, 380)], "compose", mult_b="0..*")
    uclass(d, 16, 16, 256, "main", stereo="module",
           attrs=["+ app = create_app(build_pipeline)"], ops=["+ create_app(factory): FastAPI"])
    uclass(d, 336, 16, 304, "routes", stereo="module", focal=True,
           attrs=["+ PipelineFactory = (date, Questionnaire)", "    → Pipeline"],
           ops=["+ health(request): HealthResponse", "+ create_run(payload, request): RunResult"])
    uclass(d, 16, 190, 230, "RunResult", stereo="pydantic",
           attrs=["+ schema_version: str = \"1.0\"", "+ status: succeeded | failed", "+ as_of_date: date",
                  "+ metadata: RunMetadata", "+ steps: list[StepRecord]", "+ risk_profile: Output | None",
                  "+ macro, sector: Output | None", "+ debate: DebateOutput | None",
                  "+ portfolio: Output | None", "+ failed_step: StepName | None", "+ error: str | None"])
    uclass(d, 704, 16, 210, "HealthResponse", stereo="pydantic",
           attrs=["+ status: ready | degraded", "+ service: str", "+ pipeline_configured: bool"])
    uclass(d, 373, 190, 230, "CreateRunRequest", stereo="pydantic",
           attrs=["+ as_of_date: date = utc today", "+ questionnaire"])
    uclass(d, 651, 190, 280, "QuestionnaireRequest", stereo="pydantic",
           attrs=["+ risk_tolerance: low | medium | high", "+ time_horizon: short | medium | long",
                  "+ investment_goal: 4 values", "+ investment_experience: 3 values",
                  "+ maximum_acceptable_loss_pct: 0..100", "+ liquidity_need: low | medium | high",
                  "+ reaction_to_20pct_loss: 4 values", "+ portfolio_mode: new | rebalance",
                  "+ investable_capital_pkr: ≥ 0", "+ existing_holdings: list"],
           ops=["+ validate_portfolio_details()"])
    uclass(d, 380, 320, 216, "ExistingHoldingRequest", stereo="pydantic",
           attrs=["+ ticker: str", "+ quantity: Decimal > 0", "+ average_purchase_price_pkr",
                  "+ must_keep: bool = False"])
    return d
