"""Debate Agent: Macro and Sector views -> one sector-level market view.

Profile-blind (CLAUDE.md Rule 1, ADR-0006): it receives only the Macro and
Sector outputs, never the investor's answers or constraints, so nothing it
sends to either side can quote them.

The protocol is run by this code; the model only writes each side's
arguments.

1. **Propositions**: each of the six sectors (overweight / neutral /
   underweight) and the overall market (reduce / hold / increase). Those on
   which the two views already agree are settled without debate.
2. **Round 1**: each side argues for its own stance on every disputed
   proposition.
3. **Round 2**: each side must rebut each of the other side's round-1
   arguments (``reply_to_argument_id``). An argument that replies to nothing,
   to its own side, or restates its own round-1 claim is a protocol
   violation: the side is re-prompted once, then remaining violations are
   dropped and recorded in ``warnings``.
4. **Round 3**: each side gives a final stance and an updated confidence.
   Hard cap: three rounds.
5. **Resolution** (code, not model): a proposition is resolved when both
   final stances agree. Otherwise it goes to ``unresolved`` with both sides'
   final stance, confidence and sources, for the deterministic tie-breaker
   in quant (ADR-0006); the market view holds a placeholder (``neutral``
   for a sector, ``hold`` for the overall view) and the sector is also
   listed in ``unresolved_sectors``.

Every number in the output (confidences, counts) is computed here from the
sides' stated values; the model never states a final number (Rule 3). Each
side may cite only its own agent's sources: the debate adds no new data.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, Field, ValidationError

from app.agents.provider import invoke_provider
from app.schemas.common import ContractModel, NonEmptyString, SourceCitation
from app.schemas.debate import (
    DebateArgument,
    DebateInput,
    DebateOutput,
    SidePosition,
    UnresolvedProposition,
)
from app.schemas.market_view import (
    MarketView,
    OverallStockView,
    SectorMarketView,
    SectorName,
)

PROMPT_FILE = Path(__file__).parent / "prompts" / "debate_side_v1.md"
PROMPT_VERSION = "debate_side_v1"
MAX_ROUNDS = 3

Side = Literal["macro", "sector"]
SIDES: tuple[Side, Side] = ("macro", "sector")
Topic = SectorName | Literal["overall"]
SECTORS: tuple[SectorName, ...] = (
    "Commercial Banks",
    "Oil & Gas Exploration",
    "Cement",
    "Fertilizer",
    "Technology & Communication",
    "Textile",
)
TOPICS: tuple[Topic, ...] = (*SECTORS, "overall")
SECTOR_STANCES = ("overweight", "neutral", "underweight")
OVERALL_STANCES = ("reduce", "hold", "increase")

ROUND_INSTRUCTIONS = {
    1: (
        "State your side's position on each disputed proposition in "
        "`disputed`, using exactly your side's stance from `your_view`, "
        "with your strongest evidence. Leave reply_to_argument_id empty."
    ),
    2: (
        "Rebut the other side's round-1 arguments in `opponent_arguments`: "
        "one argument per opponent argument, with reply_to_argument_id set "
        "to its argument_id. Attack its specific claim and evidence. Do not "
        "restate your own round-1 claim."
    ),
    3: (
        "Give your final position on each disputed proposition: a stance "
        "(you may change it if the other side's evidence was stronger) and "
        "an updated confidence between 0 and 1. You may set "
        "reply_to_argument_id to the round-2 argument you answer."
    ),
}


class DraftArgument(ContractModel):
    """One argument as the model writes it; ids are assigned by code."""

    # One flat list, not SectorName | Literal["overall"]: Groq's structured
    # output mishandles a union of literal types (found in a real run).
    topic: Literal[
        "Commercial Banks",
        "Oil & Gas Exploration",
        "Cement",
        "Fertilizer",
        "Technology & Communication",
        "Textile",
        "overall",
    ]
    stance: Literal[
        "overweight", "neutral", "underweight", "reduce", "hold", "increase"
    ]
    claim: NonEmptyString
    supporting_reason: NonEmptyString
    reply_to_argument_id: NonEmptyString | None = None
    evidence_source_ids: list[NonEmptyString] = Field(min_length=1)
    confidence_score: float = Field(ge=0, le=1)


class DraftRound(ContractModel):
    arguments: list[DraftArgument] = Field(min_length=1)


class StructuredOutputRunnable(Protocol):
    def invoke(self, messages: Sequence[tuple[str, str]]) -> object: ...


class StructuredChatModel(Protocol):
    def with_structured_output(
        self, schema: type[BaseModel]
    ) -> StructuredOutputRunnable: ...


class DebateAgentError(RuntimeError):
    """Raised when the debate cannot be completed safely."""


@dataclass(frozen=True)
class Position:
    stance: str
    confidence: Decimal
    source_ids: tuple[str, ...]


def _q(value: Decimal | float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def positions(view: MarketView) -> dict[Topic, Position]:
    out: dict[Topic, Position] = {
        s.sector: Position(s.stance, s.confidence_score, tuple(s.source_citation_ids))
        for s in view.sector_views
    }
    o = view.overall_stock_view
    out["overall"] = Position(o.view, o.confidence_score, tuple(o.source_citation_ids))
    return out


class DebateAgent:
    """Runs the three-round debate. The chat model is injected so the agent
    can be tested offline and can use any provider."""

    def __init__(self, model: StructuredChatModel) -> None:
        self._model = model.with_structured_output(DraftRound)
        self._template = PROMPT_FILE.read_text(encoding="utf-8")

    @classmethod
    def from_groq_env(cls) -> DebateAgent:
        """Groq through its OpenAI-compatible API, as the Sector Agent does.

        Requires GROQ_API_KEY and GROQ_MODEL in the environment.
        """
        from dotenv import load_dotenv
        from langchain_openai import ChatOpenAI

        load_dotenv()
        api_key = os.getenv("GROQ_API_KEY")
        model_name = os.getenv("GROQ_MODEL")
        if not api_key:
            raise DebateAgentError("GROQ_API_KEY is not configured")
        if not model_name:
            raise DebateAgentError("GROQ_MODEL is not configured")
        return cls(
            ChatOpenAI(
                model=model_name,
                api_key=api_key,
                base_url="https://api.groq.com/openai/v1",
                temperature=0,
                timeout=60,
                max_retries=0,
                max_tokens=1200,
                reasoning_effort="low",
            )
        )

    # ------------------------------------------------------------------ run

    def run(self, inp: DebateInput) -> DebateOutput:
        views: dict[Side, dict[Topic, Position]] = {
            "macro": positions(inp.macro_output.market_view),
            "sector": positions(inp.sector_output.market_view),
        }
        citations: dict[Side, dict[str, SourceCitation]] = {
            "macro": {c.source_id: c for c in inp.macro_output.source_citations},
            "sector": {c.source_id: c for c in inp.sector_output.source_citations},
        }
        own_context: dict[Side, dict[str, object]] = {
            "macro": {
                "macro_stance": inp.macro_output.macro_stance,
                "key_findings": [
                    f.model_dump(mode="json") for f in inp.macro_output.key_findings
                ],
            },
            "sector": {"sentiment_summary": inp.sector_output.sentiment_summary},
        }
        disputed = [
            t for t in TOPICS if views["macro"][t].stance != views["sector"][t].stance
        ]
        warnings: list[str] = []
        arguments: list[DebateArgument] = []

        if not disputed:
            arguments = [
                DebateArgument(
                    argument_id=f"R1-{side}-{i}",
                    round_number=1,
                    agent=side,
                    claim=f"{side.capitalize()} view: {t} {views[side][t].stance}.",
                    supporting_reason="Stated in the agent's market view.",
                    evidence_source_ids=list(views[side][t].source_ids),
                    topic=t,
                    stance=views[side][t].stance,
                    confidence_score=views[side][t].confidence,
                )
                for side in SIDES
                for i, t in enumerate(TOPICS, 1)
            ]
            finals = {side: views[side] for side in SIDES}
            rounds = 1
        else:
            by_round: dict[int, dict[Side, list[DebateArgument]]] = {}
            for rnd in range(1, MAX_ROUNDS + 1):
                by_round[rnd] = {}
                for side in SIDES:
                    other: Side = "sector" if side == "macro" else "macro"
                    by_round[rnd][side] = self._side_round(
                        rnd,
                        side,
                        disputed,
                        views,
                        own_context[side],
                        set(citations[side]),
                        by_round,
                        other,
                        warnings,
                    )
                arguments.extend(a for side in SIDES for a in by_round[rnd][side])
            rounds = MAX_ROUNDS
            finals = {side: dict(views[side]) for side in SIDES}
            for side in SIDES:
                for a in by_round[MAX_ROUNDS][side]:
                    assert a.topic is not None and a.stance is not None
                    assert a.confidence_score is not None
                    finals[side][a.topic] = Position(
                        a.stance, a.confidence_score, tuple(a.evidence_source_ids)
                    )

        if not arguments:
            raise DebateAgentError("The debate produced no valid arguments")
        return self._resolve(
            inp, views, finals, disputed, arguments, citations, warnings, rounds
        )

    # --------------------------------------------------------------- rounds

    def _side_round(
        self,
        rnd: int,
        side: Side,
        disputed: list[Topic],
        views: dict[Side, dict[Topic, Position]],
        context: dict[str, object],
        own_ids: set[str],
        by_round: dict[int, dict[Side, list[DebateArgument]]],
        other: Side,
        warnings: list[str],
    ) -> list[DebateArgument]:
        targets = by_round[1][other] if rnd == 2 else []
        if rnd == 2 and not targets:
            return []  # nothing of the other side's to rebut
        payload = {
            "side": side,
            "round": rnd,
            "disputed": disputed,
            "your_view": {t: views[side][t].stance for t in disputed},
            "opponent_view": {t: views[other][t].stance for t in disputed},
            "your_analysis": context,
            "your_source_ids": sorted(own_ids),
            "opponent_arguments": [
                a.model_dump(mode="json")
                for r in range(1, rnd)
                for a in by_round[r][other]
            ],
            "your_previous_arguments": [
                a.model_dump(mode="json")
                for r in range(1, rnd)
                for a in by_round[r][side]
            ],
        }
        system = self._template.format(
            side=side, round_number=rnd, round_instructions=ROUND_INSTRUCTIONS[rnd]
        )
        problems: list[str] = []
        for attempt in (1, 2):
            human = json.dumps(payload, ensure_ascii=False, sort_keys=True)
            if problems:
                human += "\n\nYour previous answer broke the protocol:\n- " + (
                    "\n- ".join(problems)
                )
            try:
                draft = DraftRound.model_validate(
                    invoke_provider(self._model, [("system", system), ("human", human)])
                )
            except ValidationError as exc:
                raise DebateAgentError(
                    f"The model returned an invalid round-{rnd} answer for {side}"
                ) from exc
            kept, problems = self._check(
                rnd, side, draft, disputed, views, own_ids, by_round, targets
            )
            if not problems:
                break
            if attempt == 2:
                warnings.extend(
                    f"Round {rnd} protocol violation by {side}: {p}" for p in problems
                )
        missing = [t for t in disputed if t not in {a.topic for a in kept}]
        if rnd != 2 and missing:
            # Round 3: a side that gives no final position keeps its view.
            warnings.append(
                f"Round {rnd}: {side} gave no valid argument on {', '.join(missing)}"
            )
        return kept

    @staticmethod
    def _check(
        rnd: int,
        side: Side,
        draft: DraftRound,
        disputed: list[Topic],
        views: dict[Side, dict[Topic, Position]],
        own_ids: set[str],
        by_round: dict[int, dict[Side, list[DebateArgument]]],
        targets: list[DebateArgument],
    ) -> tuple[list[DebateArgument], list[str]]:
        """Validate one side's round; return the valid arguments and problems."""
        kept: list[DebateArgument] = []
        problems: list[str] = []
        target_ids = {a.argument_id: a for a in targets}
        own_r1 = {a.topic: _norm(a.claim) for a in by_round.get(1, {}).get(side, [])}
        seen_topics: set[str] = set()
        answered: set[str] = set()
        for i, d in enumerate(draft.arguments, 1):
            where = f"argument {i} ({d.topic})"
            if d.topic not in disputed:
                problems.append(f"{where}: not a disputed proposition")
                continue
            allowed = OVERALL_STANCES if d.topic == "overall" else SECTOR_STANCES
            if d.stance not in allowed:
                problems.append(f"{where}: stance {d.stance} does not fit the topic")
                continue
            if not set(d.evidence_source_ids) <= own_ids:
                bad = sorted(set(d.evidence_source_ids) - own_ids)
                problems.append(f"{where}: cites sources not in your_source_ids {bad}")
                continue
            if rnd == 1:
                if d.stance != views[side][d.topic].stance:
                    problems.append(f"{where}: round 1 must defend your own stance")
                    continue
                if d.reply_to_argument_id:
                    problems.append(f"{where}: round 1 arguments reply to nothing")
                    continue
            if rnd == 2:
                target = target_ids.get(d.reply_to_argument_id or "")
                if target is None:
                    problems.append(
                        f"{where}: must reply to one of the other side's round-1 "
                        "arguments"
                    )
                    continue
                if _norm(d.claim) == own_r1.get(d.topic):
                    problems.append(f"{where}: restates your round-1 claim")
                    continue
                answered.add(target.argument_id)
            if rnd in (1, 3):
                if d.topic in seen_topics:
                    problems.append(f"{where}: second argument on the same topic")
                    continue
                seen_topics.add(d.topic)
            if rnd == 3 and d.reply_to_argument_id:
                earlier = {
                    a.argument_id
                    for r in (1, 2)
                    for s in SIDES
                    if s != side
                    for a in by_round.get(r, {}).get(s, [])
                }
                if d.reply_to_argument_id not in earlier:
                    problems.append(f"{where}: replies to an unknown argument")
                    continue
            kept.append(
                DebateArgument(
                    argument_id=f"R{rnd}-{side}-{len(kept) + 1}",
                    round_number=rnd,
                    agent=side,
                    claim=d.claim,
                    supporting_reason=d.supporting_reason,
                    reply_to_argument_id=d.reply_to_argument_id,
                    evidence_source_ids=d.evidence_source_ids,
                    topic=d.topic,
                    stance=d.stance,
                    confidence_score=_q(d.confidence_score),
                )
            )
        if rnd == 2:
            missed = sorted(set(target_ids) - answered)
            if missed:
                problems.append(f"no rebuttal of {missed}")
        return kept, problems

    # ----------------------------------------------------------- resolution

    @staticmethod
    def _resolve(
        inp: DebateInput,
        views: dict[Side, dict[Topic, Position]],
        finals: dict[Side, dict[Topic, Position]],
        disputed: list[Topic],
        arguments: list[DebateArgument],
        citations: dict[Side, dict[str, SourceCitation]],
        warnings: list[str],
        rounds: int,
    ) -> DebateOutput:
        decided: dict[Topic, Position] = {}
        unresolved: list[Topic] = []
        winners: list[Side] = []
        for t in TOPICS:
            m, s = finals["macro"][t], finals["sector"][t]
            ids = tuple(sorted(set(m.source_ids) | set(s.source_ids)))
            if m.stance == s.stance:
                decided[t] = Position(
                    m.stance, _q((m.confidence + s.confidence) / 2), ids
                )
                if t in disputed:
                    winners.extend(
                        side for side in SIDES if views[side][t].stance == m.stance
                    )
            else:
                unresolved.append(t)
                placeholder = "hold" if t == "overall" else "neutral"
                decided[t] = Position(placeholder, min(m.confidence, s.confidence), ids)

        if not disputed:
            winning: Literal["macro", "sector", "consensus", "mixed"] = "consensus"
        elif set(winners) == {"macro"}:
            winning = "macro"
        elif set(winners) == {"sector"}:
            winning = "sector"
        else:
            winning = "mixed"
        if "overall" in unresolved:
            warnings.append(
                "The overall market view was not resolved; 'hold' is a "
                "placeholder, and both positions are in 'unresolved'."
            )
        open_items = [
            UnresolvedProposition(
                topic=t,
                macro=SidePosition(
                    stance=finals["macro"][t].stance,
                    confidence_score=finals["macro"][t].confidence,
                    source_citation_ids=list(finals["macro"][t].source_ids),
                ),
                sector=SidePosition(
                    stance=finals["sector"][t].stance,
                    confidence_score=finals["sector"][t].confidence,
                    source_citation_ids=list(finals["sector"][t].source_ids),
                ),
            )
            for t in unresolved
        ]

        market_view = MarketView(
            sector_views=[
                SectorMarketView(
                    sector=t,
                    stance=decided[t].stance,
                    confidence_score=decided[t].confidence,
                    source_citation_ids=list(decided[t].source_ids),
                )
                for t in SECTORS
            ],
            overall_stock_view=OverallStockView(
                view=decided["overall"].stance,
                confidence_score=decided["overall"].confidence,
                source_citation_ids=list(decided["overall"].source_ids),
            ),
        )
        all_citations = {**citations["macro"], **citations["sector"]}
        used = {i for p in decided.values() for i in p.source_ids}
        used.update(i for a in arguments for i in a.evidence_source_ids)
        resolved = [t for t in disputed if t not in unresolved]
        summary = (
            f"The Macro and Sector views agreed on {len(TOPICS) - len(disputed)} "
            f"of {len(TOPICS)} propositions. "
            + (
                f"{len(disputed)} were debated over {rounds} rounds: "
                f"{len(resolved)} resolved"
                + (f" ({', '.join(resolved)})" if resolved else "")
                + f", {len(unresolved)} unresolved"
                + (f" ({', '.join(unresolved)})" if unresolved else "")
                + "."
                if disputed
                else "No debate was needed."
            )
        )
        return DebateOutput(
            status="success",
            as_of_date=inp.as_of_date,
            debate_summary=summary,
            arguments=arguments,
            market_view=market_view,
            winning_agent=winning,
            unresolved_sectors=[t for t in unresolved if t != "overall"],
            unresolved=open_items,
            confidence_score=_q(
                sum((p.confidence for p in decided.values()), Decimal("0"))
                / len(TOPICS)
            ),
            source_citations=[all_citations[i] for i in sorted(used)],
            warnings=list(dict.fromkeys(warnings)),
        )
