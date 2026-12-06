"""Section 6.1: sequence diagrams. One file per interaction; each stays within 5 lifelines,
12 messages and 1 combined fragment."""

from sdskit import INK, SEQ_DEFS, Diagram, activation, fragment, ink, lifeline, mlabel, msg, self_msg, seq_note

SEQ_LEGEND = [
    ("line-muted", "call"),
    ("line-muted-dashed", "return"),
    ("line-accent", "headline result"),
    ("svg:<rect x=\"{x}\" y=\"{y}\" width=\"8\" height=\"12\" transform=\"translate(6,-8)\" "
     "fill=\"rgba(31,36,48,0.06)\" stroke=\"#4a5468\" stroke-width=\"0.8\"/>", "activation"),
]


class Seq:
    def __init__(self, d: Diagram, xs: list[int]):
        self.d = d
        self.xs = xs
        d.extra_defs.append(SEQ_DEFS)
        d.legend(SEQ_LEGEND)

    def call(self, a, b, y, label, lx=None, accent=False):
        self._m(a, b, y, label, "call", lx, accent)

    def ret(self, a, b, y, label, lx=None, accent=False):
        self._m(a, b, y, label, "return" if not accent else "call", lx, accent)

    def _m(self, a, b, y, label, kind, lx, accent):
        xa, xb = self.xs[a], self.xs[b]
        s = 1 if xb > xa else -1
        if lx is None:
            msg(self.d, xa + 4 * s, xb - 4 * s, y, label, kind=kind, accent=accent)
        else:
            msg(self.d, xa + 4 * s, xb - 4 * s, y, None, kind=kind, accent=accent)
            mlabel(self.d, lx, y - 6, label, color=INK if not accent else "#1d4e89")

    def self_(self, a, y, label):
        self_msg(self.d, self.xs[a], y, label)

    def act(self, a, y1, y2):
        activation(self.d, self.xs[a], y1, y2)


def _phase_line(d: Diagram, y, x1, x2, text):
    d.zones.append(f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="{ink(0.25)}" stroke-width="0.8" '
                   f'stroke-dasharray="2,4"/>')
    mlabel(d, x1 + 8, y + 4, text, anchor="start", size=8)


def d08a() -> Diagram:
    d = Diagram(
        "seq-api-create-run", 1280, 820,
        "Sequence: create a recommendation run through the API",
        "A client posts the onboarding payload; the route rejects rebalance with 501, otherwise "
        "builds a pipeline, runs it synchronously and returns the run record.",
        "SDS §6.1a · Sequence diagram",
        subtitle="POST /api/v1/runs is synchronous: FastAPI runs the route in its worker thread pool and the "
                 "client waits for the whole run (several LLM calls).",
        caption="Figure 6.1a — API create-run sequence. A failed agent step is not an HTTP error: the route "
                "still returns 200 with status \"failed\", failed_step and the skipped steps. Step detail "
                "is in Figure 6.1b.",
        status=("Status: implemented. The web frontend's create page calls this endpoint on branch "
                "feature/frontend-integration, commit 646287c, not yet merged into main."),
        evidence=["backend/app/api/routes.py:30-82", "backend/app/main.py", "backend/app/api/schemas.py",
                  "backend/app/orchestration/composition.py:120-230", "backend/app/data/news.py"],
    )
    s = Seq(d, [120, 380, 640, 900, 1160])
    for i, (n, sub, k) in enumerate([("Client", "web app or curl", "input"),
                                     ("routes.create_run", "FastAPI route", "focal"),
                                     ("build_pipeline", "composition root", "backend"),
                                     ("run_pipeline", "orchestrator", "backend"),
                                     ("HF Dataset Hub", "news tags", "external")]):
        lifeline(d, s.xs[i], 72, 680, n, sub, kind=k)
    fragment(d, 56, 188, 1128, 436, "alt", "[questionnaire.portfolio_mode == \"rebalance\"]", div_y=252,
             else_guard="[else]")
    s.act(1, 160, 612)
    s.call(0, 1, 168, "POST /api/v1/runs  (CreateRunRequest)")
    s.ret(1, 0, 232, "501 rebalance_not_wired")
    s.act(2, 284, 460)
    s.call(1, 2, 292, "build_pipeline(as_of_date, q)")
    s.act(4, 324, 380)
    s.call(2, 4, 332, "download_news_tags(revision)", lx=770)
    s.ret(4, 2, 372, "tags parquet", lx=770)
    s.self_(2, 400, "seal_request(q); 4 agents from_groq_env()")
    s.ret(2, 1, 452, "Pipeline")
    s.act(3, 484, 572)
    s.call(1, 3, 492, "run_pipeline(pipeline, as_of_date)", lx=510)
    s.self_(3, 512, "5 steps (Fig. 6.1b)")
    s.ret(3, 1, 564, "RunResult", lx=510)
    s.ret(1, 0, 604, "200 OK · RunResult", accent=True)
    seq_note(d, 96, 692, 600, ["422: request body fails Pydantic validation (before the route).",
                               "503: no PipelineFactory registered, or build_pipeline raises.",
                               "Web app: keeps the RunResult in sessionStorage, then opens /app/analysis."])
    return d


def d08b() -> Diagram:
    d = Diagram(
        "seq-pipeline-steps", 1280, 840,
        "Sequence: pipeline step order inside one run",
        "run_pipeline calls the sealed investor step, runs the Macro and Sector steps in two threads, then "
        "the debate and the Portfolio Constructor, and assembles the run record.",
        "SDS §6.1b · Sequence diagram",
        subtitle="Each step is timed and recorded as a StepRecord. The first exception stops the run; steps "
                 "never reached are recorded as skipped.",
        caption="Figure 6.1b — Pipeline step sequence (orchestration/pipeline.py). The market lifeline stands "
                "for two worker threads (ThreadPoolExecutor, max_workers=2): both submits return futures, and "
                "both results are awaited before the debate. Only the risk constraints, never the answers, "
                "reach the Portfolio Constructor.",
        status="Status: implemented. Events (on_event) are emitted per step but no SSE stream exposes them.",
        evidence=["backend/app/orchestration/pipeline.py:72-180", "backend/app/orchestration/state.py",
                  "backend/app/orchestration/investor.py"],
    )
    s = Seq(d, [120, 380, 640, 900, 1160])
    for i, (n, sub, k) in enumerate([("run_pipeline", "orchestrator", "focal"),
                                     ("Risk Profiler", "investor.profile", "backend"),
                                     ("Macro ∥ Sector", "2 worker threads", "backend"),
                                     ("Debate Agent", "debate step", "backend"),
                                     ("Portfolio Constructor", "constructor step", "backend")]):
        lifeline(d, s.xs[i], 72, 700, n, sub, kind=k, w=168)
    s.act(0, 160, 680)
    s.act(1, 160, 216)
    s.call(0, 1, 168, "investor.profile()")
    s.ret(1, 0, 208, "RiskProfilerOutput")
    s.self_(0, 236, "MarketAgentView(as_of_date)")
    s.act(2, 280, 376)
    s.call(0, 2, 288, "submit macro(macro_input(view))", lx=250)
    s.call(0, 2, 328, "submit sector(sector_input(view))", lx=250)
    s.ret(2, 0, 368, "macro + sector outputs", lx=250)
    s.act(3, 400, 456)
    s.call(0, 3, 408, "debate(DebateInput)", lx=250)
    s.ret(3, 0, 448, "DebateOutput", lx=250)
    s.act(4, 480, 536)
    s.call(0, 4, 488, "run(input, build_context())", lx=250)
    s.ret(4, 0, 528, "PortfolioConstructorOutput", lx=250)
    fragment(d, 56, 556, 560, 68, "opt", "[a step raised StepFailed]", guard_x=132)
    s.self_(0, 588, "record failed; mark rest skipped")
    s.self_(0, 644, "RunResult(status, steps, metadata)")
    seq_note(d, 96, 716, 760, ["Macro and Sector both finish before the run stops, even if one fails.",
                               "metadata records run_id, git_sha, universe_version, component_versions."])
    return d


def d08c() -> Diagram:
    d = Diagram(
        "seq-macro-analysis", 1280, 800,
        "Sequence: macro analysis with claim enforcement",
        "The macro step reads point-in-time indicators and SBP passages, the Macro Agent asks the LLM for a "
        "structured draft, checks its citations and enforces its claims before returning.",
        "SDS §6.1c · Sequence diagram",
        subtitle="Indicators come from local Parquet as of the run date; SBP passages from the macro_sbp "
                 "Chroma namespace, published before the cut-off. The agent never sees the profile.",
        caption="Figure 6.1c — Macro analysis sequence. enforce() splits the prose into claims and verifies "
                "each against the retrieved passages plus synthetic indicator passages. In block mode a "
                "blocked sentence is removed from the output; in log_only it is kept and logged (Figure "
                "7.3). Missing required series raise ValueError before the agent runs.",
        status="Status: implemented. The Macro Agent is the only agent whose output passes through enforce().",
        evidence=["backend/app/orchestration/composition.py:74-118", "backend/app/data/macro_indicators.py",
                  "backend/app/rag/retrievers.py", "backend/app/agents/macro.py:277-369",
                  "backend/app/grounding/enforcement.py", "backend/app/agents/prompts/macro_v2.md"],
    )
    s = Seq(d, [120, 380, 640, 900, 1160])
    for i, (n, sub, k) in enumerate([("Macro step", "macro_input + macro", "backend"),
                                     ("Data Readers", "macro_indicators", "backend"),
                                     ("Retrieval Service", "Retriever macro_sbp", "backend"),
                                     ("Macro Agent", "MacroAgent.run", "focal"),
                                     ("Groq LLM API", "chat completions", "external")]):
        lifeline(d, s.xs[i], 72, 720, n, sub, kind=k)
    s.act(0, 160, 680)
    s.act(1, 160, 216)
    s.call(0, 1, 168, "load_macro_indicators(as_of)")
    s.ret(1, 0, 208, "indicators + citations")
    s.self_(0, 236, "require the 12 series_keys")
    s.act(2, 280, 336)
    s.call(0, 2, 288, "retrieve(query, k=3, as_of)", lx=250)
    s.ret(2, 0, 328, "passages before cut-off", lx=250)
    s.act(3, 360, 672)
    s.call(0, 3, 368, "run(MacroAgentInput)", lx=250)
    s.act(4, 400, 456)
    s.call(3, 4, 408, "macro_v2 prompt + JSON payload")
    s.ret(4, 3, 448, "MacroDraft (structured)")
    s.self_(3, 476, "validate; check passage ids")
    fragment(d, 56, 516, 1080, 172, "alt", "[draft valid and every cited id resolves]", div_y=620, guard_x=132)
    s.self_(3, 548, "enforce(claims, passages)")
    s.ret(3, 0, 604, "MacroAgentOutput", lx=250, accent=True)
    s.ret(3, 0, 664, "MacroAgentError", lx=250)
    return d


def d08d() -> Diagram:
    d = Diagram(
        "seq-sector-analysis", 1280, 760,
        "Sequence: sector analysis",
        "At build time the composition root downloads the news tags and selects point-in-time evidence; at "
        "run time the Sector Agent asks the LLM for sector views and rejects any citation outside a "
        "sector's own evidence.",
        "SDS §6.1d · Sequence diagram",
        subtitle="The Sector Agent receives the universe companies (identity only) and the two newest news items "
                 "per sector from the 30 days before the as-of day (cut-off 00:00 Pakistan time).",
        caption="Figure 6.1d — Sector analysis sequence. Company prices and fundamentals are not yet passed "
                "to the Sector Agent; the input carries company identity and news evidence only. The system "
                "prompt is an inline string in agents/sector.py (CLAUDE.md asks for prompt files).",
        status="Status: implemented. No claim enforcement on Sector output; only the citation-scope check.",
        evidence=["backend/app/orchestration/composition.py:143-190", "backend/app/data/news.py",
                  "backend/app/agents/sector.py:119-230", "backend/app/schemas/sector.py"],
    )
    s = Seq(d, [120, 380, 640, 900, 1160])
    for i, (n, sub, k) in enumerate([("build_pipeline", "composition root", "backend"),
                                     ("HF Dataset Hub", "news/tags", "external"),
                                     ("Sector step", "sector_input + sector", "backend"),
                                     ("Sector Agent", "SectorAnalysisAgent", "focal"),
                                     ("Groq LLM API", "chat completions", "external")]):
        lifeline(d, s.xs[i], 72, 680, n, sub, kind=k)
    s.act(0, 160, 260)
    s.act(1, 160, 216)
    s.call(0, 1, 168, "download_news_tags(revision)")
    s.ret(1, 0, 208, "tags parquet")
    s.self_(0, 228, "news_evidence(as_of, 2/sector)")
    _phase_line(d, 276, 40, 1240, "RUN TIME ↓")
    s.act(2, 300, 640)
    s.self_(2, 304, "sector_input(view)")
    s.act(3, 348, 632)
    s.call(2, 3, 356, "run(SectorAgentInput)")
    s.self_(3, 376, "allowed citation ids per sector")
    s.act(4, 420, 476)
    s.call(3, 4, 428, "system prompt + evidence JSON")
    s.ret(4, 3, 468, "SectorAnalysisDraft")
    s.self_(3, 492, "validate as MarketView")
    fragment(d, 576, 532, 560, 124, "alt", "[each sector cites only its evidence]", div_y=592,
             guard_x=652)
    s.ret(3, 2, 576, "SectorAgentOutput", accent=True)
    s.ret(3, 2, 632, "SectorAgentError")
    return d


def d08e() -> Diagram:
    d = Diagram(
        "seq-debate", 1280, 720,
        "Sequence: structured debate",
        "The Debate Agent compares the Macro and Sector market views topic by topic, debates only the "
        "disputed topics for up to three rounds, and resolves the final positions deterministically.",
        "SDS §6.1e · Sequence diagram",
        subtitle="Both sides are played by one LLM, prompted per side and per round with the debate_side_v1 "
                 "template. The agent sees the two market views only: no profile, no constraints.",
        caption="Figure 6.1e — Debate sequence. A topic is resolved only if both final stances are equal; "
                "otherwise it is listed as unresolved with a neutral/hold placeholder. winning_agent is "
                "macro, sector, consensus or mixed. The round cap is MAX_ROUNDS = 3 with no extension.",
        status="Status: implemented as ADR-0006 describes (that ADR is still Proposed). A protocol violation "
               "after one re-prompt becomes a warning, not a failure.",
        evidence=["backend/app/agents/debate.py:169-330", "backend/app/agents/prompts/debate_side_v1.md",
                  "backend/app/schemas/debate.py", "backend/app/schemas/market_view.py",
                  "docs/adr/0006-market-debate-and-quant-tiebreaker.md"],
    )
    s = Seq(d, [200, 640, 1080])
    for i, (n, sub, k) in enumerate([("Debate step", "run_pipeline", "backend"),
                                     ("Debate Agent", "DebateAgent.run", "focal"),
                                     ("Groq LLM API", "chat completions", "external")]):
        lifeline(d, s.xs[i], 72, 580, n, sub, kind=k, w=180)
    s.act(1, 160, 536)
    s.call(0, 1, 168, "run(DebateInput)")
    s.self_(1, 192, "positions(); find disputed topics")
    fragment(d, 576, 240, 600, 156, "loop", "[round 1..3 × side macro, sector]", guard_x=652)
    s.act(2, 272, 328)
    s.call(1, 2, 280, "side prompt: round, disputed, rebuttal targets")
    s.ret(2, 1, 320, "DraftRound")
    s.self_(1, 348, "validate protocol; re-prompt once")
    s.self_(1, 420, "resolve: equal final stance → resolved")
    s.self_(1, 468, "winning_agent, market_view")
    s.ret(1, 0, 528, "DebateOutput", accent=True)
    seq_note(d, 96, 600, 640, ["No disputed topic: one synthetic round from the two views, no LLM call.",
                               "Round 2 for a side is skipped when the other side made no round-1 argument."])
    return d


def d08f() -> Diagram:
    d = Diagram(
        "seq-portfolio-construction", 1280, 780,
        "Sequence: portfolio construction",
        "The Portfolio Constructor gets weights and the audit trail from the quant engine, asks the LLM "
        "once for prose, keeps each prose field only if it passes the number guard, and validates the result.",
        "SDS §6.1f · Sequence diagram",
        subtitle="All numbers come from app/quant (CLAUDE.md Rule 3). The LLM writes the debate summary and "
                 "per-ticker rationales only, and may not state a figure quant did not return.",
        caption="Figure 6.1f — Portfolio construction sequence (new portfolio). check_text rejects a field "
                "that states an unknown number or a banned term; that field keeps the deterministic text and a "
                "warning is recorded. If the LLM call itself fails, every field keeps the deterministic text.",
        status="Status: implemented for new portfolios. The rebalance branch (constraint solver, no LLM call) "
               "is reachable only from scripts/run_rebalance_check.py.",
        evidence=["backend/app/agents/portfolio_constructor.py:201-460", "backend/app/quant/allocation.py",
                  "backend/app/quant/portfolio_output.py", "backend/app/agents/prompts/portfolio_constructor_v1.md"],
    )
    s = Seq(d, [140, 480, 820, 1160])
    for i, (n, sub, k) in enumerate([("Constructor step", "run_pipeline", "backend"),
                                     ("Portfolio Constructor", "PortfolioConstructor", "focal"),
                                     ("Quant Engine", "app/quant", "backend"),
                                     ("Groq LLM API", "chat completions", "external")]):
        lifeline(d, s.xs[i], 72, 680, n, sub, kind=k, w=176)
    s.act(1, 160, 652)
    s.call(0, 1, 168, "run(input, build_context())")
    s.act(2, 200, 256)
    s.call(1, 2, 208, "allocate_new_portfolio(c, debate)")
    s.ret(2, 1, 248, "AllocationResult (bp)")
    s.act(2, 280, 336)
    s.call(1, 2, 288, "build_new_portfolio_output(...)")
    s.ret(2, 1, 328, "output + audit trail")
    s.act(3, 360, 416)
    s.call(1, 3, 368, "prose payload, allowed numbers", lx=650)
    s.ret(3, 1, 408, "ConstructorProse", lx=650)
    fragment(d, 416, 428, 340, 124, "alt", "[field passes check_text]", div_y=492,
             else_guard="[else: field fails, or call raised]", guard_x=492, else_x=492)
    s.self_(1, 456, "use LLM text")
    s.self_(1, 516, "keep quant text + warning")
    s.self_(1, 572, "model_validate (caps, sum)")
    s.ret(1, 0, 644, "PortfolioConstructorOutput", accent=True)
    return d


