"""Sections 6.2-6.3: state machines and activity diagrams."""

from sdskit import Diagram, decision, end_dot, lanes, mlabel, seq_note, start_dot

STATE_LEGEND = [("backend", "state"), ("optional", "implicit (not stored)"), ("focal", "state to notice"),
                ("svg:<circle cx=\"{x}\" cy=\"{y}\" r=\"5\" transform=\"translate(10,0)\" fill=\"#000000\"/>",
                 "start"),
                ("svg:<circle cx=\"{x}\" cy=\"{y}\" r=\"6\" transform=\"translate(10,0)\" fill=\"#fafaf7\" "
                 "stroke=\"#000000\" stroke-width=\"1.2\"/><circle cx=\"{x}\" cy=\"{y}\" r=\"3.5\" "
                 "transform=\"translate(10,0)\" fill=\"#000000\"/>", "end"),
                ("line-muted", "transition")]
ACT_LEGEND = [("backend", "action"), ("focal", "key action"),
              ("svg:<rect x=\"{x}\" y=\"{y}\" width=\"9\" height=\"9\" fill=\"#ffffff\" stroke=\"#000000\" "
               "stroke-width=\"1\" transform=\"translate(10,-6) rotate(45 {x} {y})\"/>", "decision"),
              STATE_LEGEND[3], STATE_LEGEND[4], ("line-muted", "control flow")]


# ===================================================================== state
def d09a() -> Diagram:
    d = Diagram(
        "state-pipeline-step", 1280, 560,
        "State machine: pipeline step and run status",
        "Lifecycle of one pipeline step as recorded in StepRecord: pending and running are implicit, and "
        "every step ends as succeeded, failed or skipped; the run fails if any step failed.",
        "SDS §6.2a · State machine",
        subtitle="Five steps per run, in fixed order: risk_profiler, macro, sector, debate, "
                 "portfolio_constructor. Only terminal states are stored.",
        caption="Figure 6.2a — Step lifecycle (orchestration/pipeline.py). step() records started_at before "
                "calling the step function and finished_at after it. The record list always has exactly five "
                "entries, in order. There is no retry, cancel or timeout transition in the code.",
        status="Status: implemented. Pending and Running are never persisted or streamed.",
        evidence=["backend/app/orchestration/pipeline.py:80-180", "backend/app/schemas/run.py:30-63"],
    )
    start_dot(d, 64, 220)
    d.arrow([(70, 220), (100, 220)], "muted")
    d.arrow([(280, 220), (380, 220)], "muted")
    mlabel(d, 330, 212, "step() called")
    d.arrow([(560, 204), (620, 204), (620, 128), (740, 128)], "muted")
    mlabel(d, 628, 166, "fn returns", anchor="start")
    d.arrow([(560, 236), (620, 236), (620, 312), (740, 312)], "muted")
    mlabel(d, 628, 272, "fn raises", anchor="start")
    mlabel(d, 628, 288, "/ StepFailed", anchor="start")
    d.arrow([(190, 252), (190, 392), (380, 392)], "muted")
    mlabel(d, 288, 384, "[earlier step failed]")
    d.arrow([(940, 128), (992, 128)], "muted")
    d.arrow([(940, 312), (992, 312)], "muted")
    d.arrow([(560, 392), (612, 392)], "muted")
    end_dot(d, 1000, 128)
    end_dot(d, 1000, 312)
    end_dot(d, 620, 392)
    d.node(100, 188, 180, 64, "Pending", "no record yet", kind="optional")
    d.node(380, 188, 180, 64, "Running", "started_at = now()", kind="optional")
    d.node(740, 96, 200, 64, "Succeeded", "status = succeeded")
    d.node(740, 280, 200, 64, "Failed", "status = failed, error", kind="focal")
    d.node(380, 360, 180, 64, "Skipped", "status = skipped")
    seq_note(d, 740, 392, 500, ["Run status: failed if any step failed, else succeeded.",
                                "failed_step names the step; error holds its message",
                                "(truncated to 500 characters)."])
    d.legend(STATE_LEGEND)
    return d


def d09b() -> Diagram:
    d = Diagram(
        "state-debate-topic", 1280, 600,
        "State machine: one debate topic",
        "Lifecycle of one debate topic (a sector or the overall market): agreed topics resolve at once, "
        "disputed topics are argued for up to three rounds and end resolved or unresolved.",
        "SDS §6.2b · State machine",
        subtitle="The debate has seven topics: the six universe sectors plus \"overall\". Each one follows "
                 "this machine independently inside one DebateAgent.run call.",
        caption="Figure 6.2b — Debate topic lifecycle (agents/debate.py, _resolve). Resolved keeps the shared "
                "stance with the mean confidence. Unresolved gets a placeholder (neutral for a sector, hold for "
                "overall) and both final positions are listed in unresolved[]; the Quant Engine's tie-break "
                "then picks the side with less stock exposure (ADR-0006, Proposed).",
        status="Status: implemented. MAX_ROUNDS = 3, no extension. If no topic is disputed, "
               "winning_agent = consensus and no LLM call is made.",
        evidence=["backend/app/agents/debate.py:64-77", "backend/app/agents/debate.py:207-270",
                  "backend/app/agents/debate.py:443-520", "backend/app/quant/allocation.py:102-128"],
    )
    start_dot(d, 64, 200)
    d.arrow([(70, 200), (100, 200)], "muted")
    d.arrow([(200, 168), (200, 104), (400, 104)], "muted")
    mlabel(d, 300, 96, "[stances equal]")
    d.arrow([(200, 232), (200, 300), (400, 300)], "muted")
    mlabel(d, 300, 292, "[differ] / n = 1")
    d.arrow([(470, 264), (470, 224), (550, 224), (550, 264)], "muted")
    mlabel(d, 510, 216, "[n < 3] / n += 1")
    d.arrow([(620, 284), (690, 284), (690, 200), (840, 200)], "muted")
    mlabel(d, 765, 192, "[final stances equal]")
    d.arrow([(620, 316), (690, 316), (690, 396), (840, 396)], "muted")
    mlabel(d, 765, 416, "[final stances differ]")
    d.arrow([(600, 104), (950, 104), (950, 168)], "muted")
    mlabel(d, 775, 96, "/ consensus")
    d.arrow([(1060, 200), (1112, 200)], "muted")
    d.arrow([(1060, 396), (1112, 396)], "muted")
    end_dot(d, 1120, 200)
    end_dot(d, 1120, 396)
    d.node(100, 168, 200, 64, "Compared", "macro vs sector stance")
    d.node(400, 72, 200, 64, "Agreed", "not debated")
    d.node(400, 264, 220, 72, "In debate", "round n of 3", sub2="per side: argue / rebut")
    d.node(840, 168, 220, 64, "Resolved", "shared stance kept", kind="focal")
    d.node(840, 360, 220, 72, "Unresolved", "placeholder neutral | hold", sub2="→ quant tie-break")
    seq_note(d, 100, 464, 640, ["Round 1: each side defends its own stance with its own evidence.",
                                "Round 2: each side must rebut the other side's round-1 arguments.",
                                "Round 3: final positions; a side that gives none keeps its view."])
    d.legend(STATE_LEGEND)
    return d


# ===================================================================== activity
def d10a() -> Diagram:
    d = Diagram(
        "activity-end-to-end-run", 1280, 600,
        "Activity: end-to-end recommendation run",
        "Swimlane activity of one run across the client, the API, the rule-based code and the LLM agents, "
        "from the onboarding payload to the returned run record.",
        "SDS §6.3a · Activity diagram (swimlane)",
        subtitle="Numbers are produced only in the rule-based lane; LLM agents produce market views and "
                 "prose. Steps run in the order shown; Macro and Sector run in two threads.",
        caption="Figure 6.3a — End-to-end run. Validation failures return 422 before this flow starts. If any "
                "step raises, the remaining steps are skipped and the run record is returned with status "
                "\"failed\" (Figure 6.2a). The risk constraints go from Profile investor straight to the "
                "allocation; the LLM agents never receive them.",
        status=("Status: implemented for new portfolios. The client is the web frontend's questionnaire "
                "(branch feature/frontend-integration, not yet merged) or any API caller."),
        evidence=["backend/app/api/routes.py", "backend/app/orchestration/pipeline.py",
                  "backend/app/agents/", "backend/app/quant/allocation.py"],
    )
    lanes(d, 40, 72, 1200, [96, 112, 112, 112], ["Client", "API", "Rule-based\ncode", "LLM agents\n(Groq)"])
    start_dot(d, 264, 120)
    d.arrow([(264, 126), (264, 200)], "muted")
    d.arrow([(332, 224), (364, 224)], "muted")
    d.arrow([(380, 208), (380, 128)], "muted")
    mlabel(d, 388, 172, "[rebalance] / 501", anchor="start")
    d.arrow([(396, 224), (480, 224), (480, 312)], "muted")
    mlabel(d, 440, 216, "[new]")
    d.arrow([(548, 336), (640, 336), (640, 424)], "muted")
    d.arrow([(708, 448), (752, 448)], "muted")
    d.arrow([(820, 424), (820, 336), (892, 336)], "muted")
    d.arrow([(1028, 336), (1100, 336), (1100, 424)], "muted")
    d.arrow([(1168, 448), (1204, 448), (1204, 248)], "muted")
    d.arrow([(1160, 200), (1160, 128)], "accent")
    end_dot(d, 380, 120)
    end_dot(d, 1160, 120)
    decision(d, 380, 224)
    d.node(196, 200, 136, 48, "Validate request", "build pipeline")
    d.node(412, 312, 136, 48, "Profile investor", "rules → constraints")
    d.node(572, 424, 136, 48, "Analyse markets", "macro ∥ sector")
    d.node(752, 424, 136, 48, "Debate", "disputed topics")
    d.node(892, 312, 136, 48, "Allocate", "tie-break, weights", kind="focal")
    d.node(1032, 424, 136, 48, "Write prose", "guarded, fallback")
    d.node(1092, 200, 136, 48, "Return record", "200 · RunResult")
    d.legend(ACT_LEGEND)
    return d


def d10b() -> Diagram:
    d = Diagram(
        "activity-risk-profiling", 1280, 560,
        "Activity: risk profiling rules",
        "How the rule-based Risk Profiler turns questionnaire answers into a risk level, portfolio limits "
        "and behavioural flags, without any LLM.",
        "SDS §6.3b · Activity diagram",
        subtitle="Willingness and capacity are each scored 0–6 and mapped to a level; the lower level wins. "
                 "A beginner is never placed above moderate.",
        caption="Figure 6.3b — Risk profiling (agents/risk_profiler.py, rules version risk-rules-v1). Points: "
                "tolerance low/medium/high = 0/1/2; reaction sell_all 0, sell_some 1, hold or buy_more 2; goal "
                "preservation 0, income or balanced 1, growth 2; horizon short/medium/long = 0/1/2; liquidity "
                "need high/medium/low = 0/1/2; loss limit < 10% = 0, < 25% = 1, else 2.",
        status="Status: implemented. Deterministic: same answers, same constraints.",
        evidence=["backend/app/agents/risk_profiler.py:40-240", "backend/app/schemas/risk_profiler.py"],
    )
    start_dot(d, 64, 160)
    d.arrow([(70, 160), (96, 160)], "muted")
    d.arrow([(296, 160), (336, 160)], "muted")
    d.arrow([(536, 160), (576, 160)], "muted")
    d.arrow([(796, 160), (930, 160)], "muted")
    d.arrow([(962, 160), (1040, 160)], "muted")
    mlabel(d, 1001, 148, "[yes]")
    d.arrow([(946, 176), (946, 328)], "muted")
    mlabel(d, 954, 260, "[no]", anchor="start")
    d.arrow([(1140, 192), (1140, 360), (1056, 360)], "muted")
    d.arrow([(836, 360), (776, 360)], "muted")
    d.arrow([(556, 360), (496, 360)], "muted")
    d.arrow([(276, 360), (204, 360)], "muted")
    end_dot(d, 196, 360)
    decision(d, 946, 160)
    mlabel(d, 946, 134, "beginner and aggressive?")
    d.node(96, 128, 200, 64, "Score willingness", "tolerance + reaction + goal", sub2="0..6")
    d.node(336, 128, 200, 64, "Score capacity", "horizon + liquidity + loss", sub2="0..6")
    d.node(576, 128, 220, 64, "Map and keep lower", "≤2 cons · ≤4 mod · else agg", sub2="min(willing, capacity)")
    d.node(1040, 128, 200, 64, "Cap at moderate", "experience_cap_applied")
    d.node(836, 328, 220, 64, "Look up LIMITS", "equity / stock / sector cap", sub2="min_liq = 100 − equity",
           kind="focal")
    d.node(556, 328, 220, 64, "Raise flags", "7 possible, e.g.", sub2="panic_selling_risk")
    d.node(276, 328, 220, 64, "Build output", "constraints, rationale,", sub2="warnings")
    seq_note(d, 556, 416, 500, ["LIMITS, % (max equity / single stock / sector):",
                                "  conservative   30 /  5 / 15",
                                "  moderate       60 / 10 / 25",
                                "  aggressive     85 / 15 / 35"])
    d.legend(ACT_LEGEND)
    return d


def d10c() -> Diagram:
    d = Diagram(
        "activity-allocation", 1280, 560,
        "Activity: deterministic allocation algorithm",
        "How the Quant Engine turns the risk constraints and the debate outcome into integer basis-point "
        "weights per ticker plus CASH.",
        "SDS §6.3c · Activity diagram",
        subtitle="allocate_new_portfolio is pure: same inputs, same weights. Every step adds a plain-English "
                 "note that becomes part of the audit trail.",
        caption="Figure 6.3c — Allocation (quant/allocation.py, params allocation_v1: equity_use reduce 0.50, "
                "hold 0.75, increase 1.00; sector_tilt 0.5). A sector's cap is min(max_sector_pct, "
                "max_single_stock_pct × its eligible stocks), so a sector with no eligible stock has cap 0. "
                "The final check raises AllocationError instead of returning weights that break a constraint.",
        status="Status: implemented. Inverse-volatility selection (quant/selection.py) exists but the pipeline "
               "passes no price series, so the within-sector split is equal.",
        evidence=["backend/app/quant/allocation.py:82-400", "backend/app/quant/params/allocation_v1.yaml",
                  "backend/app/quant/universe.py", "backend/app/quant/selection.py"],
    )
    start_dot(d, 64, 160)
    d.arrow([(70, 160), (96, 160)], "muted")
    d.arrow([(296, 160), (336, 160)], "muted")
    d.arrow([(556, 160), (596, 160)], "muted")
    d.arrow([(796, 160), (836, 160)], "muted")
    d.arrow([(946, 192), (946, 284)], "muted")
    d.arrow([(962, 300), (1040, 300)], "muted")
    mlabel(d, 1001, 292, "[over cap]")
    d.arrow([(1140, 332), (1140, 356), (946, 356), (946, 316)], "muted")
    mlabel(d, 1043, 376, "repeat until none")
    d.arrow([(930, 300), (796, 300)], "muted")
    mlabel(d, 863, 292, "[all within]")
    d.arrow([(596, 300), (556, 300)], "muted")
    d.arrow([(336, 300), (296, 300)], "muted")
    d.arrow([(196, 332), (196, 392)], "muted")
    end_dot(d, 196, 400)
    decision(d, 946, 300)
    d.node(96, 128, 200, 64, "Tie-break", "unresolved topics:", sub2="less stock exposure")
    d.node(336, 128, 220, 64, "Ceiling and budget", "min(max_eq, 100 − min_liq)", sub2="× equity_use[overall]")
    d.node(596, 128, 200, 64, "Eligible stocks", "listed on as_of date", sub2="per sector")
    d.node(836, 128, 220, 64, "Tilt sectors", "1 ± 0.5 × confidence", sub2="rescale to budget",
           kind="focal")
    d.node(1040, 268, 200, 64, "Spill excess", "to sectors with room,", sub2="else to CASH")
    d.node(596, 268, 200, 64, "Equal split", "per sector, floor", sub2="to basis points")
    d.node(336, 268, 220, 64, "CASH gets the rest", "10 000 bp − Σ stocks")
    d.node(96, 268, 200, 64, "Check hard caps", "else AllocationError")
    d.legend(ACT_LEGEND)
    return d


