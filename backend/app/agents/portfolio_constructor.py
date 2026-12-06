"""Portfolio Constructor: constraints + debate verdict -> final portfolio.

Mode "new" only. Two stages, in this order:

1. **Numbers, deterministic** (CLAUDE.md Rule 3). ``app.quant`` computes every
   weight and amount (``allocate_new_portfolio`` with the equal within-sector
   split, then ``build_new_portfolio_output``). That output is the source of
   truth for every number and is also the fallback text.
2. **Prose, one model call.** The model rewrites ``debate_summary`` and each
   line's ``rationale`` in plain English. It receives only tickers, sectors,
   percentages, the constraint percentages, the debate summary and the
   tie-break explanations: never capital, amounts, holdings or anything from
   the investor's answers (Rule 1).

Every field the model writes passes a guard: it must be non-empty, mention no
universe ticker outside the portfolio, and contain no number (digits or the
words one..hundred) other than a percentage that was sent, compared as
``Decimal``. A field that fails keeps the deterministic text and adds a
warning naming the field and the reason. There is exactly one model call per
run and no retry until something passes (Rule 2). One audit entry records the
model, the prompt version and how many fields kept the model's text.
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import ValidationError, model_validator

from app.agents.provider import invoke_provider
from app.agents.debate import StructuredChatModel
from app.quant.allocation import AllocationResult, allocate_new_portfolio
from app.quant.params import AllocationParams, load_allocation_params
from app.quant.constraint_solver import Holding, rebalance
from app.quant.portfolio_output import (
    build_new_portfolio_output,
    build_rebalance_portfolio_output,
)
from app.quant.universe import Universe, load_universe
from app.schemas.common import ContractModel
from app.schemas.portfolio import (
    PortfolioBuildContext,
    PortfolioConstructorInput,
    PortfolioConstructorOutput,
)

PROMPT_FILE = Path(__file__).parent / "prompts" / "portfolio_constructor_v1.md"
PROMPT_VERSION = "portfolio_constructor_v1"
ACTOR = "portfolio_constructor"
PROSE_STEP = "prose"
SUMMARY_FIELD = "debate_summary"
RATIONALES_FIELD = "rationales"

# A number in digits: 1,000.50 or 2.5 or 7.
_DIGITS = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
_WORDS = re.compile(r"[a-z]+")
_JOIN = re.compile(r"[ \t]*-[ \t]*|[ \t]+")
_UNITS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
}
_TEENS = {
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}
_TENS = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}


class TickerRationale(ContractModel):
    ticker: str
    rationale: str


class ConstructorProse(ContractModel):
    """The model's whole answer: text only, no numbers of its own.

    ``rationales`` is a list, not a dict: Groq's strict structured output
    requires ``additionalProperties: false`` on every object, so a dict is
    rejected and every call failed. A dict-shaped answer is still accepted
    and converted, so callers and fakes that send a dict keep working.
    """

    debate_summary: str
    rationales: list[TickerRationale]

    @model_validator(mode="before")
    @classmethod
    def _accept_dict(cls, data: Any) -> Any:
        if isinstance(data, dict) and isinstance(data.get("rationales"), dict):
            data = {
                **data,
                "rationales": [
                    {"ticker": t, "rationale": r}
                    for t, r in data["rationales"].items()
                ],
            }
        return data

    def by_ticker(self) -> dict[str, str]:
        return {r.ticker: r.rationale for r in self.rationales}


class PortfolioConstructorError(ValueError):
    """The constructor cannot handle these inputs."""


class PortfolioConstructor:
    """Builds the final portfolio. The chat model and the clock are injected,
    so the constructor runs offline in tests and never reads the clock in its
    own logic."""

    def __init__(
        self,
        model: StructuredChatModel,
        now: Callable[[], datetime],
        *,
        model_id: str = "unspecified",
        universe: Universe | None = None,
        params: AllocationParams | None = None,
        price_lookup: Callable[[str, date], Decimal] | None = None,
    ) -> None:
        self._model = model.with_structured_output(ConstructorProse)
        self._now = now
        self._model_id = model_id
        self._universe = universe if universe is not None else load_universe()
        self._params = params if params is not None else load_allocation_params()
        self._price_lookup = price_lookup
        self._template = PROMPT_FILE.read_text(encoding="utf-8")

    @classmethod
    def from_groq_env(
        cls,
        now: Callable[[], datetime] | None = None,
        *,
        price_lookup: Callable[[str, date], Decimal] | None = None,
    ) -> PortfolioConstructor:
        """Groq through its OpenAI-compatible API, as the Debate Agent does.

        Requires GROQ_API_KEY and GROQ_MODEL in the environment. ``now``
        defaults to the UTC wall clock; this is the composition root, not
        the logic.
        """
        from dotenv import load_dotenv
        from langchain_openai import ChatOpenAI

        load_dotenv()
        api_key = os.getenv("GROQ_API_KEY")
        model_name = os.getenv("GROQ_MODEL")
        if not api_key:
            raise PortfolioConstructorError("GROQ_API_KEY is not configured")
        if not model_name:
            raise PortfolioConstructorError("GROQ_MODEL is not configured")
        return cls(
            ChatOpenAI(
                model=model_name,
                api_key=api_key,
                base_url="https://api.groq.com/openai/v1",
                temperature=0,
                timeout=60,
                max_retries=0,
                max_tokens=900,
            ),
            now if now is not None else _utc_now,
            model_id=f"groq:{model_name}",
            price_lookup=price_lookup,
        )

    # ------------------------------------------------------------------ run

    def run(
        self,
        constructor_input: PortfolioConstructorInput,
        context: PortfolioBuildContext,
    ) -> PortfolioConstructorOutput:
        constraints = constructor_input.risk_constraints
        debate = constructor_input.debate_output

        # 1. Numbers: quant only (Rule 3). No price series in the pipeline,
        # so the within-sector split is the equal one.
        result = allocate_new_portfolio(
            constraints,
            debate,
            self._universe,
            context.as_of_date,
            self._params,
            within_sector_weights=None,
        )
        if context.portfolio_mode == "rebalance":
            holdings = [
                Holding(
                    ticker=holding.ticker,
                    quantity=_whole_quantity(holding.ticker, holding.quantity),
                    price_paisa=_to_paisa(holding.ticker, holding.current_price_pkr),
                    must_keep=holding.must_keep,
                )
                for holding in context.existing_holdings
            ]
            held_tickers = {holding.ticker for holding in holdings}
            prices_paisa: dict[str, int] = {}
            for ticker, bp in result.weights_bp.items():
                if ticker == "CASH" or ticker in held_tickers or bp == 0:
                    continue
                if self._price_lookup is None:
                    raise PortfolioConstructorError(
                        f"No current-price lookup configured for target ticker {ticker}"
                    )
                try:
                    price = self._price_lookup(ticker, context.as_of_date)
                except Exception as exc:
                    raise PortfolioConstructorError(
                        f"Could not look up current price for {ticker}: {exc}"
                    ) from exc
                prices_paisa[ticker] = _to_paisa(ticker, price)
            target_prices_paisa = dict(prices_paisa)
            solved = rebalance(
                constraints,
                result.weights_bp,
                holdings,
                _to_paisa("investable capital", context.investable_capital_pkr),
                self._universe,
                context.as_of_date,
                prices_paisa,
            )
            return build_rebalance_portfolio_output(
                result,
                solved,
                constraints,
                debate,
                context,
                self._universe,
                self._now(),
                target_prices_paisa=target_prices_paisa,
            )
        base = build_new_portfolio_output(
            result, constraints, debate, context, self._universe, self._now()
        )

        # 2. Prose: one call, guarded per field.
        payload, allowed = prose_payload(base, result)
        summary = base.debate_summary
        rationales = {line.ticker: line.rationale for line in base.allocations}
        n_fields = 1 + len(rationales)
        accepted = 0
        warnings: list[str] = []
        failure: str | None = None

        human = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        try:
            raw = invoke_provider(
                self._model, [("system", self._template), ("human", human)]
            )
        except Exception as exc:  # noqa: BLE001 - any provider failure keeps quant's text
            failure = f"the model call failed ({type(exc).__name__})"
            raw = None
        prose: ConstructorProse | None = None
        if failure is None:
            try:
                prose = ConstructorProse.model_validate(raw)
            except ValidationError:
                failure = "the model's answer failed validation"
        if failure is not None:
            warnings.append(_fallback("all fields", failure))
        else:
            assert prose is not None
            portfolio = set(rationales)
            banned = sorted(set(self._universe.tickers()) - portfolio)
            known = sorted(
                set(self._universe.tickers()) | portfolio, key=len, reverse=True
            )

            reason = check_text(prose.debate_summary, allowed, banned, known)
            if reason is None:
                summary = prose.debate_summary
                accepted += 1
            else:
                warnings.append(_fallback(SUMMARY_FIELD, reason))

            given = prose.by_ticker()
            if len(given) != len(prose.rationales) or set(given) != portfolio:
                missing = sorted(portfolio - set(given))
                extra = sorted(set(given) - portfolio)
                duplicates = sorted(
                    ticker
                    for ticker, count in Counter(
                        rationale.ticker for rationale in prose.rationales
                    ).items()
                    if count > 1
                )
                warnings.append(
                    _fallback(
                        RATIONALES_FIELD,
                        f"ticker set differs from the portfolio "
                        f"(missing {missing}, extra {extra}, "
                        f"duplicates {duplicates})",
                    )
                )
            else:
                for ticker in rationales:  # portfolio line order
                    reason = check_text(
                        given[ticker], allowed, banned, known
                    )
                    if reason is None:
                        rationales[ticker] = given[ticker]
                        accepted += 1
                    else:
                        warnings.append(
                            _fallback(f"{RATIONALES_FIELD}[{ticker}]", reason)
                        )

        # 3. Rebuild with full validation, and record the step.
        explanation = (
            f"Explanation text from model {self._model_id} with prompt "
            f"{PROMPT_VERSION}: {accepted} of {n_fields} fields kept the model's "
            f"text, {n_fields - accepted} kept the deterministic text"
            + (f"; {failure}." if failure is not None else ".")
        )
        data = base.model_dump()
        data["debate_summary"] = summary
        for line in data["allocations"]:
            line["rationale"] = rationales[line["ticker"]]
        data["audit_trail"].append(
            {
                "sequence": base.audit_trail[-1].sequence + 1,
                "timestamp": self._now(),
                "actor": ACTOR,
                "step": PROSE_STEP,
                "explanation": explanation,
            }
        )
        data["warnings"] = [*base.warnings, *warnings]
        return PortfolioConstructorOutput.model_validate(data)


def _to_paisa(name: str, amount_pkr: Decimal) -> int:
    paisa = amount_pkr * 100
    if paisa != paisa.to_integral_value():
        raise PortfolioConstructorError(f"{name} price has fractions of a paisa")
    return int(paisa)


def _whole_quantity(ticker: str, quantity: Decimal) -> int:
    if quantity != quantity.to_integral_value():
        raise PortfolioConstructorError(f"{ticker} quantity must be a whole share")
    return int(quantity)


# ------------------------------------------------------------------ payload


def prose_payload(
    output: PortfolioConstructorOutput, result: AllocationResult
) -> tuple[dict[str, Any], frozenset[Decimal]]:
    """What the model may see (Rule 1), and the numbers it may write.

    Built from tickers, sectors, percentages and stance text only: no
    capital, no amounts, no holdings, nothing from the investor's answers.
    """
    sector_totals: dict[str, Decimal] = {}
    for line in output.allocations:
        if line.sector is not None:
            sector_totals[line.sector] = (
                sector_totals.get(line.sector, Decimal(0)) + line.weight_pct
            )
    c = output.constraints_applied
    limits = {
        "max_equity_pct": c.max_equity_pct,
        "min_liquidity_pct": c.min_liquidity_pct,
        "max_single_stock_pct": c.max_single_stock_pct,
        "max_sector_pct": c.max_sector_pct,
    }
    payload: dict[str, Any] = {
        "lines": [
            {
                "ticker": line.ticker,
                "sector": line.sector,
                "weight_pct": str(line.weight_pct),
            }
            for line in output.allocations
        ],
        "sector_totals_pct": {s: str(v) for s, v in sector_totals.items()},
        "constraints": {
            "risk_level": c.risk_level,
            "time_horizon": c.time_horizon,
            **{k: str(v) for k, v in limits.items()},
        },
        "debate_summary": output.debate_summary,
        "tie_breaks": [tb.explanation for tb in result.tie_breaks],
    }
    allowed = frozenset(
        [line.weight_pct for line in output.allocations]
        + list(sector_totals.values())
        + list(limits.values())
    )
    return payload, allowed


# -------------------------------------------------------------------- guard


def check_text(
    text: str,
    allowed: Iterable[Decimal],
    banned_tickers: Iterable[str],
    known_tickers: Iterable[str],
) -> str | None:
    """Why ``text`` may not be used, or ``None`` if it passes.

    ``known_tickers`` are blanked out before numbers are read, so a ticker
    never counts as a number.
    """
    if not text.strip():
        return "empty text"
    for ticker in banned_tickers:
        if re.search(rf"\b{re.escape(ticker)}\b", text):
            return f"mentions ticker {ticker}, which is not in the portfolio"
    scrubbed = text
    for ticker in known_tickers:
        scrubbed = re.sub(rf"\b{re.escape(ticker)}\b", " ", scrubbed)
    allowed_set = set(allowed)
    for token, value in extract_numbers(scrubbed):
        if value not in allowed_set:
            return f"number {token!r} was not among the supplied percentages"
    return None


def extract_numbers(text: str) -> list[tuple[str, Decimal]]:
    """Every number in ``text``: digits, then the words one..hundred.

    Returns (as written, value). ``1,000`` is one thousand; ``twenty-five``
    and ``twenty five`` are 25; ``one hundred`` is 100.
    """
    found = [
        (m.group(), Decimal(m.group().replace(",", ""))) for m in _DIGITS.finditer(text)
    ]
    lower = text.lower()
    matches = list(_WORDS.finditer(lower))
    words = [m.group() for m in matches]
    i = 0
    while i < len(words):
        word = words[i]
        # Words combine only across a hyphen or spaces, never punctuation:
        # "ninety, one" is 90 and 1, "ninety-one" is 91.
        joined = i + 1 < len(words) and _JOIN.fullmatch(
            lower[matches[i].end() : matches[i + 1].start()]
        )
        nxt = words[i + 1] if joined else ""
        if word in _TENS:
            if nxt in _UNITS:
                found.append((f"{word}-{nxt}", Decimal(_TENS[word] + _UNITS[nxt])))
                i += 1
            else:
                found.append((word, Decimal(_TENS[word])))
        elif word in _UNITS:
            if nxt == "hundred":
                found.append((f"{word} hundred", Decimal(_UNITS[word] * 100)))
                i += 1
            else:
                found.append((word, Decimal(_UNITS[word])))
        elif word in _TEENS:
            found.append((word, Decimal(_TEENS[word])))
        elif word == "hundred":
            found.append((word, Decimal(100)))
        i += 1
    return found


def _fallback(field: str, reason: str) -> str:
    return (
        f"Portfolio Constructor prose: {field} kept the deterministic text ({reason})."
    )


def _utc_now() -> datetime:
    return datetime.now(UTC)
