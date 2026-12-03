from datetime import date
from typing import Literal

from pydantic import Field, model_validator

from .common import (
    ConfidenceScore,
    ContractModel,
    NonEmptyString,
    SourceCitation,
)

from .macro import MacroAgentOutput
from .sector import SectorAgentOutput
from .market_view import MarketView, SectorName


class DebateInput(ContractModel):
    """Inputs received by Debate Agent."""

    schema_version: str = "2.0"

    as_of_date: date

    macro_output: MacroAgentOutput

    sector_output: SectorAgentOutput

    @model_validator(mode="after")
    def validate_analysis_dates(self):
        if self.macro_output.as_of.date() != self.as_of_date:
            raise ValueError(
                "Macro output timestamp does not match debate date"
            )

        if self.sector_output.as_of_date != self.as_of_date:
            raise ValueError(
                "Sector output date does not match debate date"
            )

        return self


class DebateArgument(ContractModel):
    """One argument presented during the debate."""

    argument_id: NonEmptyString

    round_number: int = Field(
        ge=1,
        le=3,
    )

    agent: Literal[
        "macro",
        "sector",
    ]

    claim: NonEmptyString

    supporting_reason: NonEmptyString

    reply_to_argument_id: NonEmptyString | None = None

    evidence_source_ids: list[NonEmptyString] = Field(
        default_factory=list
    )

    # The proposition argued, the stance taken and, in round 3, the agent's
    # updated confidence. Optional so earlier producers stay valid.
    topic: SectorName | Literal["overall"] | None = None

    stance: Literal[
        "overweight",
        "neutral",
        "underweight",
        "reduce",
        "hold",
        "increase",
    ] | None = None

    confidence_score: ConfidenceScore | None = None


class SidePosition(ContractModel):
    """One side's final position on a proposition the debate left open."""

    stance: Literal[
        "overweight",
        "neutral",
        "underweight",
        "reduce",
        "hold",
        "increase",
    ]

    confidence_score: ConfidenceScore

    source_citation_ids: list[NonEmptyString] = Field(
        min_length=1
    )


class UnresolvedProposition(ContractModel):
    """A sector or the overall view on which Macro and Sector still disagree
    after round 3. Quant's tie-breaker decides it (ADR-0006)."""

    topic: SectorName | Literal["overall"]

    macro: SidePosition

    sector: SidePosition

    @model_validator(mode="after")
    def validate_stances(self):
        allowed = (
            {"reduce", "hold", "increase"}
            if self.topic == "overall"
            else {"overweight", "neutral", "underweight"}
        )

        for side in (self.macro, self.sector):
            if side.stance not in allowed:
                raise ValueError(
                    f"Stance {side.stance} does not fit topic {self.topic}"
                )

        if self.macro.stance == self.sector.stance:
            raise ValueError(
                f"{self.topic} is not unresolved: both sides agree"
            )

        return self


class DebateOutput(ContractModel):
    """Final output from Debate Agent."""

    schema_version: str = "2.0"

    status: Literal[
        "success",
        "partial",
        "failed",
    ]

    as_of_date: date

    debate_summary: NonEmptyString

    arguments: list[DebateArgument] = Field(
        min_length=1
    )

    market_view: MarketView

    winning_agent: Literal[
        "macro",
        "sector",
        "consensus",
        "mixed",
    ]

    unresolved_sectors: list[SectorName] = Field(
        default_factory=list
    )

    # Both sides' final positions on every unresolved proposition, sectors
    # and overall, for quant's tie-breaker. The market view holds only a
    # placeholder (neutral / hold) for these.
    unresolved: list[UnresolvedProposition] = Field(
        default_factory=list
    )

    confidence_score: ConfidenceScore

    source_citations: list[SourceCitation] = Field(
        min_length=1
    )

    warnings: list[str] = Field(
        default_factory=list
    )

    @model_validator(mode="after")
    def validate_debate(self):
        arguments_by_id = {
            argument.argument_id: argument
            for argument in self.arguments
        }

        if len(arguments_by_id) != len(self.arguments):
            raise ValueError(
                "Debate argument IDs must be unique"
            )

        for argument in self.arguments:
            if argument.reply_to_argument_id is None:
                continue

            target = arguments_by_id.get(
                argument.reply_to_argument_id
            )

            if target is None:
                raise ValueError(
                    "Reply references an unknown argument"
                )

            if target.round_number >= argument.round_number:
                raise ValueError(
                    "A reply must reference an argument from an earlier round"
                )

            if target.agent == argument.agent:
                raise ValueError(
                    "An agent cannot reply to its own argument"
                )

        if len(self.unresolved_sectors) != len(
            set(self.unresolved_sectors)
        ):
            raise ValueError(
                "Unresolved sectors must be unique"
            )

        topics = [item.topic for item in self.unresolved]

        if len(topics) != len(set(topics)):
            raise ValueError(
                "Unresolved propositions must be unique"
            )

        if set(topics) - {"overall"} != set(self.unresolved_sectors):
            raise ValueError(
                "unresolved and unresolved_sectors list different sectors"
            )

        citation_ids = {
            citation.source_id
            for citation in self.source_citations
        }

        referenced_ids = set()

        for item in self.unresolved:
            referenced_ids.update(item.macro.source_citation_ids)
            referenced_ids.update(item.sector.source_citation_ids)

        for argument in self.arguments:
            referenced_ids.update(argument.evidence_source_ids)

        for sector in self.market_view.sector_views:
            referenced_ids.update(sector.source_citation_ids)

        referenced_ids.update(
            self.market_view.overall_stock_view.source_citation_ids
        )

        missing = referenced_ids - citation_ids

        if missing:
            raise ValueError(
                f"Unknown debate citations: {missing}"
            )

        return self
