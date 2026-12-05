"""HTTP request and health response contracts."""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal

from pydantic import Field, model_validator

from app.schemas.common import ContractModel


def _utc_today() -> date:
    return datetime.now(timezone.utc).date()


class ExistingHoldingRequest(ContractModel):
    ticker: str
    quantity: Decimal = Field(gt=0)
    average_purchase_price_pkr: Decimal | None = Field(default=None, gt=0)
    must_keep: bool = False


class QuestionnaireRequest(ContractModel):
    risk_tolerance: Literal["low", "medium", "high"]
    time_horizon: Literal["short", "medium", "long"]
    investment_goal: Literal[
        "capital_preservation", "income", "balanced_growth", "capital_growth"
    ]
    investment_experience: Literal["beginner", "intermediate", "experienced"]
    maximum_acceptable_loss_pct: Decimal = Field(ge=0, le=100)
    liquidity_need: Literal["low", "medium", "high"]
    portfolio_mode: Literal["new", "rebalance"]
    investable_capital_pkr: Decimal = Field(ge=0)
    existing_holdings: list[ExistingHoldingRequest] = Field(default_factory=list)
    reaction_to_20pct_loss: Literal[
        "sell_all", "sell_some", "hold", "buy_more"
    ]

    @model_validator(mode="after")
    def validate_portfolio_details(self):
        if self.portfolio_mode == "new" and self.investable_capital_pkr <= 0:
            raise ValueError("A new portfolio requires positive investable capital")

        if self.portfolio_mode == "rebalance" and not self.existing_holdings:
            raise ValueError("Rebalancing requires at least one existing holding")

        tickers = [holding.ticker for holding in self.existing_holdings]
        if len(tickers) != len(set(tickers)):
            raise ValueError("Duplicate existing holdings are not allowed")

        return self


class CreateRunRequest(ContractModel):
    """Investor onboarding payload for one recommendation run."""

    as_of_date: date = Field(default_factory=_utc_today)
    questionnaire: QuestionnaireRequest


class HealthResponse(ContractModel):
    status: str
    service: str = "psx-advisor-api"
    pipeline_configured: bool
