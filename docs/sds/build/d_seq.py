"""Section 6.1: sequence diagrams. One file per interaction; each stays within 5 lifelines,
12 messages and 1 combined fragment."""

from sdskit import Diagram, activation, fragment, ink, lifeline, mlabel, msg, self_msg, seq_note

TOP, BOX = 4, 40  # participant boxes: top edge, height


class Seq:
    """Lifeline x positions plus call / return / self-message helpers (y = arrow line)."""

    def __init__(self, d: Diagram, xs: list[int]):
        self.d = d
        self.xs = xs

    def parts(self, specs, bottom):
        """specs: (name, sub, kind, width) per lifeline; boxes at TOP and at ``bottom``."""
        for x, (n, sub, k, w) in zip(self.xs, specs):
            lifeline(self.d, x, TOP, bottom, n, sub, kind=k, w=w, h=BOX)

    def call(self, a, b, y, label):
        self._m(a, b, y, label, "call")

    def ret(self, a, b, y, label):
        self._m(a, b, y, label, "return")

    def _m(self, a, b, y, label, kind):
        xa, xb = self.xs[a], self.xs[b]
        s = 1 if xb > xa else -1
        msg(self.d, xa + 5 * s, xb - 5 * s, y, label, kind=kind)

    def self_(self, a, y, label):
        self_msg(self.d, self.xs[a], y, label, dy=18)

    def act(self, a, y1, y2):
        activation(self.d, self.xs[a], y1, y2)


def _phase_line(d: Diagram, y, x1, x2, text):
    d.zones.append(f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="{ink(0.45)}" stroke-width="1" '
                   f'stroke-dasharray="2,4"/>')
    mlabel(d, x1 + 8, y + 4, text, anchor="start")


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
                "feature/frontend-integration, commit ffcf76f."),
        evidence=["backend/app/api/routes.py:30-82", "backend/app/main.py", "backend/app/api/schemas.py",
                  "backend/app/orchestration/composition.py:120-230", "backend/app/data/news.py"],
    )
    d.width, d.height = 1000, 608
    s = Seq(d, [62, 335, 559, 744, 929])
    s.parts([("Client", "web app or curl", "input", 124), ("routes.create_run", "FastAPI route", "focal", 160),
             ("build_pipeline", "composition root", "backend", 150), ("run_pipeline", "orchestrator", "backend", 136),
             ("HF Dataset Hub", "news tags", "external", 132)], 488)
    fragment(d, 12, 88, 972, 384, "alt", '[questionnaire.portfolio_mode == "rebalance"]', div_y=138,
             else_guard="[else]", guard_x=348)
    s.act(1, 68, 462)
    s.call(0, 1, 76, "POST /api/v1/runs (CreateRunRequest)")
    s.ret(1, 0, 126, "501 rebalance_not_wired")
    s.act(2, 158, 332)
    s.call(1, 2, 166, "build_pipeline(as_of_date, q)")
    s.self_(2, 172, "4 agents: from_groq_env()")
    s.self_(2, 204, "Retriever(VectorStore, macro_sbp)")
    s.act(4, 238, 282)
    s.call(2, 4, 246, "download_news_tags(revision)")
    s.ret(4, 2, 274, "tags parquet")
    s.self_(2, 292, "seal_request(q)")
    s.ret(2, 1, 324, "Pipeline")
    s.act(3, 348, 430)
    s.call(1, 3, 356, "run_pipeline(pipeline, as_of_date)")
    s.self_(3, 372, "five pipeline steps")
    s.ret(3, 1, 422, "RunResult")
    s.ret(1, 0, 454, "200 OK, RunResult")
    seq_note(d, 12, 540, 560, ["422: request body fails Pydantic validation (before the route).",
                               "503: no PipelineFactory, or build_pipeline raises (e.g. no tags file).",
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
    d.width, d.height = 992, 580
    s = Seq(d, [70, 280, 490, 690, 890])
    s.parts([("run_pipeline", "orchestrator", "focal", 130), ("Risk Profiler", "investor.profile", "backend", 136),
             ("Macro ∥ Sector", "2 worker threads", "backend", 140), ("Debate Agent", "debate step", "backend", 130),
             ("Portfolio Constructor", "constructor step", "backend", 186)], 476)
    s.act(0, 68, 460)
    s.act(1, 68, 112)
    s.call(0, 1, 76, "investor.profile()")
    s.ret(1, 0, 104, "RiskProfilerOutput")
    s.self_(0, 122, "MarketAgentView(as_of_date)")
    s.act(2, 164, 238)
    s.call(0, 2, 172, "submit macro(macro_input(view))")
    s.call(0, 2, 202, "submit sector(sector_input(view))")
    s.ret(2, 0, 230, "macro + sector outputs")
    s.act(3, 254, 298)
    s.call(0, 3, 262, "debate(DebateInput)")
    s.ret(3, 0, 290, "DebateOutput")
    s.act(4, 314, 358)
    s.call(0, 4, 322, "run(input, build_context())")
    s.ret(4, 0, 350, "PortfolioConstructorOutput")
    fragment(d, 12, 366, 360, 54, "opt", "[a step raised StepFailed]", guard_x=84)
    s.self_(0, 394, "record failed; mark rest skipped")
    s.self_(0, 434, "RunResult(status, steps, metadata)")
    seq_note(d, 12, 528, 560, ["Macro and Sector both finish before the run stops, even if one fails.",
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
    d.width, d.height = 984, 540
    s = Seq(d, [70, 287, 477, 667, 902])
    s.parts([("Macro step", "macro_input + macro", "backend", 140), ("Data Readers", "macro_indicators", "backend", 130),
             ("Retrieval Service", "Retriever macro_sbp", "backend", 156), ("Macro Agent", "MacroAgent.run", "focal", 130),
             ("Groq LLM API", "chat completions", "external", 136)], 492)
    s.act(0, 68, 470)
    s.act(1, 68, 112)
    s.call(0, 1, 76, "load_macro_indicators(as_of)")
    s.ret(1, 0, 104, "indicators + citations")
    s.self_(0, 122, "require the 12 series_keys")
    s.act(2, 164, 208)
    s.call(0, 2, 172, "retrieve(query, k=3, as_of)")
    s.ret(2, 0, 200, "passages before cut-off")
    s.act(3, 224, 470)
    s.call(0, 3, 232, "run(MacroAgentInput)")
    s.act(4, 254, 298)
    s.call(3, 4, 262, "macro_v2 prompt + JSON payload")
    s.ret(4, 3, 290, "MacroDraft (structured)")
    s.self_(3, 308, "validate; check passage ids")
    fragment(d, 12, 342, 960, 134, "alt", "[draft valid and every cited id resolves]", div_y=430, guard_x=84)
    s.self_(3, 370, "enforce(claims, passages)")
    s.ret(3, 0, 416, "MacroAgentOutput")
    s.ret(3, 0, 462, "MacroAgentError")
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
        caption="Figure 6.1d — Sector analysis sequence. The input carries company identity and news evidence; "
                "company prices and fundamentals are planned inputs.",
        status="Status: implemented. Sector output passes the citation-scope check; claim enforcement is planned.",
        evidence=["backend/app/orchestration/composition.py:143-190", "backend/app/data/news.py",
                  "backend/app/agents/sector.py:119-230", "backend/app/schemas/sector.py"],
    )
    d.width, d.height = 996, 552
    s = Seq(d, [74, 291, 491, 691, 921])
    s.parts([("build_pipeline", "composition root", "backend", 140), ("HF Dataset Hub", "news/tags", "external", 132),
             ("Sector step", "sector_input + sector", "backend", 164),
             ("Sector Agent", "SectorAnalysisAgent", "focal", 150),
             ("Groq LLM API", "chat completions", "external", 136)], 504)
    s.act(0, 68, 150)
    s.act(1, 68, 112)
    s.call(0, 1, 76, "download_news_tags(revision)")
    s.ret(1, 0, 104, "tags parquet")
    s.self_(0, 122, "news_evidence(as_of, 2/sector)")
    _phase_line(d, 166, 12, 984, "run time ↓")
    s.act(2, 182, 482)
    s.self_(2, 190, "sector_input(view)")
    s.act(3, 232, 478)
    s.call(2, 3, 240, "run(SectorAgentInput)")
    s.self_(3, 256, "allowed citation ids per sector")
    s.act(4, 298, 342)
    s.call(3, 4, 306, "system prompt + evidence JSON")
    s.ret(4, 3, 334, "SectorAnalysisDraft")
    s.self_(3, 352, "validate as MarketView")
    fragment(d, 392, 386, 390, 102, "alt", "[each sector cites only its evidence]", div_y=444)
    s.ret(3, 2, 430, "SectorAgentOutput")
    s.ret(3, 2, 474, "SectorAgentError")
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
    d.width, d.height = 780, 478
    s = Seq(d, [80, 340, 690])
    s.parts([("Debate step", "run_pipeline", "backend", 150), ("Debate Agent", "DebateAgent.run", "focal", 150),
             ("Groq LLM API", "chat completions", "external", 150)], 374)
    s.act(1, 68, 358)
    s.call(0, 1, 76, "run(DebateInput)")
    s.self_(1, 94, "positions(); find disputed topics")
    fragment(d, 296, 128, 460, 124, "loop", "[round 1..3 × side macro, sector]")
    s.act(2, 164, 208)
    s.call(1, 2, 172, "side prompt: round, disputed, rebuttal targets")
    s.ret(2, 1, 200, "DraftRound")
    s.self_(1, 218, "validate protocol; re-prompt once")
    s.self_(1, 268, "resolve: equal final stance → resolved")
    s.self_(1, 302, "winning_agent, market_view")
    s.ret(1, 0, 350, "DebateOutput")
    seq_note(d, 12, 426, 560, ["No disputed topic: one synthetic round from the two views, no LLM call.",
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
    d.width, d.height = 832, 522
    s = Seq(d, [78, 293, 548, 748])
    s.parts([("Constructor step", "run_pipeline", "backend", 150),
             ("Portfolio Constructor", "PortfolioConstructor", "focal", 186),
             ("Quant Engine", "app/quant", "backend", 130), ("Groq LLM API", "chat completions", "external", 136)], 474)
    s.act(1, 68, 458)
    s.call(0, 1, 76, "run(input, build_context())")
    s.act(2, 98, 142)
    s.call(1, 2, 106, "allocate_new_portfolio(c, debate)")
    s.ret(2, 1, 134, "AllocationResult (bp)")
    s.act(2, 158, 202)
    s.call(1, 2, 166, "build_new_portfolio_output(...)")
    s.ret(2, 1, 194, "output + audit trail")
    s.act(3, 218, 262)
    s.call(1, 3, 226, "prose payload, allowed numbers")
    s.ret(3, 1, 254, "ConstructorProse")
    fragment(d, 220, 270, 380, 118, "alt", "[field passes check_text]", div_y=328,
             else_guard="[else: field fails, or call raised]", guard_x=342, else_x=342)
    s.self_(1, 296, "use LLM text")
    s.self_(1, 356, "keep quant text + warning")
    s.self_(1, 402, "model_validate (caps, sum)")
    s.ret(1, 0, 450, "PortfolioConstructorOutput")
    return d


