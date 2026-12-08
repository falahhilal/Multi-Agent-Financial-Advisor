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
    d.width, d.height = 984, 380
    start_dot(d, 24, 140)
    d.arrow([(32, 140), (60, 140)])
    d.arrow([(210, 140), (310, 140)], label="step() called")
    d.arrow([(470, 124), (520, 124), (520, 60), (610, 60)], label="fn returns", seg=2)
    d.arrow([(470, 156), (520, 156), (520, 220), (610, 220)])
    mlabel(d, 512, 194, "fn raises", anchor="end")
    mlabel(d, 512, 211, "/ StepFailed", anchor="end")
    d.arrow([(135, 172), (135, 322), (310, 322)], label="[earlier step failed]", seg=1)
    d.arrow([(790, 60), (834, 60)])
    d.arrow([(790, 220), (834, 220)])
    d.arrow([(470, 322), (514, 322)])
    end_dot(d, 844, 60)
    end_dot(d, 844, 220)
    end_dot(d, 524, 322)
    d.node(60, 108, 150, 64, "Pending", "no record yet", kind="optional", shape="rounded")
    d.node(310, 108, 160, 64, "Running", "started_at = now()", kind="optional", shape="rounded")
    d.node(610, 28, 180, 64, "Succeeded", "status = succeeded", shape="rounded")
    d.node(610, 188, 180, 64, "Failed", "status = failed, error", kind="focal", shape="rounded")
    d.node(310, 290, 160, 64, "Skipped", "status = skipped", shape="rounded")
    seq_note(d, 560, 290, 410, ["Run status: failed if any step failed, else succeeded.",
                                "failed_step names the step; error holds its message",
                                "(truncated to 500 characters).",
                                "Pending and Running (dashed) are not stored."])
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
    d.width, d.height = 984, 416
    start_dot(d, 32, 190)
    d.arrow([(40, 190), (60, 190)])
    d.arrow([(150, 158), (150, 68), (372, 68)], label="[stances equal]", seg=1)
    d.arrow([(240, 190), (372, 190)], label="[differ] / n = 1")
    d.arrow([(440, 238), (440, 272), (496, 272), (496, 238)], label="[n < 3] / n += 1", side="below", seg=1)
    d.arrow([(562, 190), (714, 190)], label="[final stances equal]")
    d.arrow([(562, 226), (640, 226), (640, 354), (714, 354)], label="[final stances differ]", seg=1, side="right")
    d.arrow([(562, 68), (816, 68), (816, 158)], label="/ consensus", seg=1)
    d.arrow([(918, 190), (938, 190)])
    d.arrow([(918, 354), (938, 354)])
    end_dot(d, 948, 190)
    end_dot(d, 948, 354)
    d.node(60, 158, 180, 64, "Compared", "macro vs sector stance", shape="rounded")
    d.node(372, 40, 190, 56, "Agreed", "not debated", shape="rounded")
    d.node(372, 158, 190, 80, "In debate", "round n of 3", sub2="per side: argue / rebut", shape="rounded")
    d.node(714, 158, 204, 64, "Resolved", "shared stance kept", kind="focal", shape="rounded")
    d.node(714, 318, 204, 72, "Unresolved", "placeholder neutral | hold", sub2="→ quant tie-break",
           shape="rounded")
    seq_note(d, 60, 330, 500, ["Round 1: each side defends its own stance with its own evidence.",
                               "Round 2: each side must rebut the other side's round-1 arguments.",
                               "Round 3: final positions; a side that gives none keeps its view."])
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
                "(branch feature/frontend-integration) or any API caller."),
        evidence=["backend/app/api/routes.py", "backend/app/orchestration/pipeline.py",
                  "backend/app/agents/", "backend/app/quant/allocation.py"],
    )
    d.width, d.height = 644, 690
    # vertical swimlanes: Client | API | Rule-based code | LLM agents (Groq)
    xs = [12, 152, 312, 472, 632]
    d.raw('<rect x="12" y="12" width="620" height="654" fill="none" stroke="#000000" stroke-width="1"/>'
          '<line x1="12" y1="44" x2="632" y2="44" stroke="#000000" stroke-width="1"/>'
          + "".join(f'<line x1="{x}" y1="12" x2="{x}" y2="666" stroke="#000000" stroke-width="1"/>'
                    for x in xs[1:-1]), "zones")
    for i, nm in enumerate(["Client", "API", "Rule-based code", "LLM agents (Groq)"]):
        mlabel(d, (xs[i] + xs[i + 1]) / 2, 33, nm, size=13, mask=False, layer="zones", bold=True)
    start_dot(d, 82, 80)
    d.arrow([(82, 88), (82, 128), (158, 128)])
    d.arrow([(232, 152), (232, 184)])
    d.arrow([(216, 200), (92, 200)], label="[rebalance] / 501")
    d.arrow([(232, 216), (232, 270), (316, 270)], label="[new]", seg=0, side="right")
    d.arrow([(392, 294), (392, 342), (478, 342)])
    d.arrow([(552, 366), (552, 390)])
    d.arrow([(552, 438), (552, 486), (466, 486)])
    d.arrow([(392, 510), (392, 558), (478, 558)])
    d.arrow([(552, 582), (552, 630), (306, 630)])
    d.arrow([(158, 630), (92, 630)])
    end_dot(d, 82, 200)
    end_dot(d, 82, 630)
    decision(d, 232, 200)
    d.node(158, 104, 148, 48, "Validate request", "build pipeline", shape="rounded")
    d.node(316, 246, 152, 48, "Profile investor", "rules → constraints", shape="rounded")
    d.node(478, 318, 148, 48, "Analyse markets", "macro ∥ sector", shape="rounded")
    d.node(478, 390, 148, 48, "Debate", "disputed topics", shape="rounded")
    d.node(318, 462, 148, 48, "Allocate", "tie-break, weights", kind="focal", shape="rounded")
    d.node(478, 534, 148, 48, "Write prose", "guarded, fallback", shape="rounded")
    d.node(158, 606, 148, 48, "Return record", "200 · RunResult", shape="rounded")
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
    d.width, d.height = 564, 718
    start_dot(d, 134, 36)
    d.arrow([(134, 44), (134, 64)])
    d.arrow([(134, 128), (134, 152)])
    d.arrow([(134, 216), (134, 240)])
    d.arrow([(134, 304), (134, 336)])
    d.arrow([(150, 352), (310, 352)], label="[yes]", side="below")
    d.arrow([(134, 368), (134, 408)], label="[no]", side="right")
    d.arrow([(410, 380), (410, 440), (244, 440)], seg=1)
    d.arrow([(134, 472), (134, 496)])
    d.arrow([(134, 560), (134, 584)])
    d.arrow([(134, 648), (134, 674)])
    end_dot(d, 134, 684)
    decision(d, 134, 352, "beginner and aggressive?")
    d.node(24, 64, 220, 64, "Score willingness", "tolerance + reaction + goal", sub2="0..6", shape="rounded")
    d.node(24, 152, 220, 64, "Score capacity", "horizon + liquidity + loss", sub2="0..6", shape="rounded")
    d.node(24, 240, 220, 64, "Map and keep lower", "≤2 cons · ≤4 mod · else agg", sub2="min(willing, capacity)",
           shape="rounded")
    d.node(310, 324, 200, 56, "Cap at moderate", "experience_cap_applied", shape="rounded")
    d.node(24, 408, 220, 64, "Look up LIMITS", "equity / stock / sector cap", sub2="min_liq = 100 − equity",
           kind="focal", shape="rounded")
    d.node(24, 496, 220, 64, "Raise flags", "7 possible, e.g.", sub2="panic_selling_risk", shape="rounded")
    d.node(24, 584, 220, 64, "Build output", "constraints, rationale,", sub2="warnings", shape="rounded")
    seq_note(d, 290, 490, 250, ["LIMITS, % (max equity /",
                                "single stock / sector):",
                                "  conservative   30 /  5 / 15",
                                "  moderate       60 / 10 / 25",
                                "  aggressive     85 / 15 / 35"])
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
    d.width, d.height = 534, 830
    start_dot(d, 134, 36)
    d.arrow([(134, 44), (134, 64)])
    d.arrow([(134, 128), (134, 152)])
    d.arrow([(134, 216), (134, 240)])
    d.arrow([(134, 304), (134, 328)])
    d.arrow([(134, 392), (134, 452)])
    d.arrow([(150, 468), (310, 468)], label="[over cap]")
    d.arrow([(410, 436), (410, 420), (134, 420)], label="repeat until none", seg=1)
    d.arrow([(134, 484), (134, 528)], label="[all within]", side="right")
    d.arrow([(134, 592), (134, 616)])
    d.arrow([(134, 672), (134, 696)])
    d.arrow([(134, 760), (134, 786)])
    end_dot(d, 134, 796)
    decision(d, 134, 468)
    d.node(24, 64, 220, 64, "Tie-break", "unresolved topics:", sub2="less stock exposure", shape="rounded")
    d.node(24, 152, 220, 64, "Ceiling and budget", "min(max_eq, 100 − min_liq)", sub2="× equity_use[overall]",
           shape="rounded")
    d.node(24, 240, 220, 64, "Eligible stocks", "listed on as_of date", sub2="per sector", shape="rounded")
    d.node(24, 328, 220, 64, "Tilt sectors", "1 ± 0.5 × confidence", sub2="rescale to budget",
           kind="focal", shape="rounded")
    d.node(310, 436, 200, 64, "Spill excess", "to sectors with room,", sub2="else to CASH", shape="rounded")
    d.node(24, 528, 220, 64, "Equal split", "per sector, floor", sub2="to basis points", shape="rounded")
    d.node(24, 616, 220, 56, "CASH gets the rest", "10 000 bp − Σ stocks", shape="rounded")
    d.node(24, 696, 220, 64, "Check hard caps", "else AllocationError", shape="rounded")
    return d


