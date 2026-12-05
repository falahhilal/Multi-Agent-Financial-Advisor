from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.schemas.run import RunMetadata, RunResult


AS_OF = date(2026, 12, 5)


def questionnaire(mode: str = "new") -> dict[str, object]:
    return {
        "risk_tolerance": "medium",
        "time_horizon": "long",
        "investment_goal": "balanced_growth",
        "investment_experience": "intermediate",
        "maximum_acceptable_loss_pct": "15",
        "liquidity_need": "medium",
        "portfolio_mode": mode,
        "investable_capital_pkr": "500000",
        "existing_holdings": [],
        "reaction_to_20pct_loss": "hold",
    }


def test_health_reports_unconfigured_pipeline() -> None:
    client = TestClient(create_app())
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["pipeline_configured"] is False
    assert response.json()["status"] == "degraded"


def test_new_run_returns_clear_503_until_composition_is_registered() -> None:
    client = TestClient(create_app())
    response = client.post(
        "/api/v1/runs",
        json={"as_of_date": AS_OF.isoformat(), "questionnaire": questionnaire()},
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "pipeline_not_configured"


def test_rebalance_is_not_silently_treated_as_new() -> None:
    data = questionnaire("rebalance")
    data["existing_holdings"] = [
        {"ticker": "HBL", "quantity": "100", "average_purchase_price_pkr": "250", "must_keep": False}
    ]
    client = TestClient(create_app())
    response = client.post(
        "/api/v1/runs",
        json={"as_of_date": AS_OF.isoformat(), "questionnaire": data},
    )
    assert response.status_code == 501
    assert response.json()["detail"]["code"] == "rebalance_not_wired"


def test_new_run_uses_injected_factory_and_returns_run_result(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api import routes

    seen: dict[str, object] = {}
    sentinel_pipeline = object()

    def factory(as_of_date: date, investor_questionnaire: object) -> object:
        seen["date"] = as_of_date
        seen["questionnaire"] = investor_questionnaire
        return sentinel_pipeline

    expected = RunResult(
        status="failed",
        as_of_date=AS_OF,
        metadata=RunMetadata(
            run_id="test-run",
            started_at=datetime(2026, 12, 5, tzinfo=timezone.utc),
            finished_at=datetime(2026, 12, 5, tzinfo=timezone.utc),
            component_versions={},
        ),
        steps=[],
        failed_step="risk_profiler",
        error="test failure",
    )
    calls: list[object] = []

    def fake_run_pipeline(pipeline: object, as_of_date: date) -> RunResult:
        calls.extend([pipeline, as_of_date])
        return expected

    monkeypatch.setattr(routes, "run_pipeline", fake_run_pipeline)
    client = TestClient(create_app(pipeline_factory=factory))
    response = client.post(
        "/api/v1/runs",
        json={"as_of_date": AS_OF.isoformat(), "questionnaire": questionnaire()},
    )

    assert response.status_code == 200
    assert response.json()["metadata"]["run_id"] == "test-run"
    assert seen["date"] == AS_OF
    assert calls == [sentinel_pipeline, AS_OF]
