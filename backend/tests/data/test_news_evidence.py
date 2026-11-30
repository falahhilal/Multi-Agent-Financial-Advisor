"""Tests for app/data/news.py (synthetic rows, no network)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.agents.sector import SectorAnalysisAgent
from app.data import news
from app.schemas.sector import SectorAgentInput

AS_OF = date(2024, 6, 10)
CUTOFF = datetime(2024, 6, 9, 19, 0, tzinfo=timezone.utc)  # 10 June 00:00 PKT
RETRIEVED = datetime(2026, 11, 30, tzinfo=timezone.utc)
TICKERS = {"LUCK": "Cement", "HBL": "Commercial Banks", "OGDC": "Oil & Gas Exploration"}


def row(aid: str, when: datetime, sectors: list[str], **kw: Any) -> dict[str, Any]:
    return {
        "source_dataset": "news_gdelt_fulltext",
        "article_id": aid,
        "url": f"https://www.dawn.com/news/{aid}",
        "title": f"Headline {aid}",
        "first_public_at": when,
        "related_tickers": [],
        "related_sectors": sectors,
        "title_sectors": [],
        "market_relevant": True,
        "is_primary": True,
        "sentiment_label": "positive",
        "sentiment_score": 0.41237,
        **kw,
    }


def _ev(rows: list[dict[str, Any]], **kw: Any) -> news.NewsEvidence:
    return news.news_evidence(
        rows, AS_OF, retrieved_at=RETRIEVED, ticker_sectors=TICKERS, **kw
    )


def test_cutoff_is_start_of_the_as_of_day_in_pakistan() -> None:
    assert news.cutoff_for(AS_OF) == CUTOFF
    ev = _ev(
        [
            row("before", CUTOFF - timedelta(seconds=1), ["Cement"]),
            row("same_day", CUTOFF, ["Cement"]),  # first public on 10 June PKT
            row("later", CUTOFF + timedelta(days=3), ["Cement"]),
            row("too_old", CUTOFF - timedelta(days=31), ["Cement"]),
        ]
    )
    assert [i.news_id for i in ev.items] == ["before"]
    assert ev.items[0].published_at == date(2024, 6, 9)  # PKT date, not after as-of


def test_filters_duplicates_unscored_off_topic_and_untagged() -> None:
    t = CUTOFF - timedelta(days=1)
    ev = _ev(
        [
            row("ok", t, ["Cement"]),
            row("dup", t, ["Cement"], is_primary=False),
            row("unscored", t, ["Cement"], sentiment_label=None),
            row("politics", t, ["Cement"], market_relevant=False),
            row(
                "headline_sector",
                t,
                ["Textile"],
                market_relevant=False,
                title_sectors=["Textile"],
            ),
            row("no_sector", t, []),
            row("untitled", t, ["Cement"], title=None),
            row("undated", None, ["Cement"]),  # type: ignore[arg-type]
        ]
    )
    assert sorted(i.news_id for i in ev.items) == ["headline_sector", "ok"]
    assert ev.counts["no_sector"] == 1 and ev.counts["no_date"] == 1


def test_keeps_newest_per_sector() -> None:
    rows = [row(f"c{i}", CUTOFF - timedelta(hours=i + 1), ["Cement"]) for i in range(5)]
    rows.append(row("bank", CUTOFF - timedelta(days=20), ["Commercial Banks"]))
    ev = _ev(rows, per_sector=2)
    assert [i.news_id for i in ev.items] == ["bank", "c1", "c0"]  # oldest first
    assert ev.counts["kept_Cement"] == 2


def test_tickers_kept_only_when_they_match_the_sectors() -> None:
    t = CUTOFF - timedelta(days=1)
    ev = _ev(
        [
            row("match", t, ["Cement"], related_tickers=["LUCK"]),
            row("wider", t, ["Cement", "Commercial Banks"], related_tickers=["LUCK"]),
            row("delisted", t, ["Fertilizer"], related_tickers=["ENGRO"]),
        ]
    )
    by = {i.news_id: i for i in ev.items}
    assert by["match"].related_tickers == ["LUCK"]
    assert by["wider"].related_tickers == []  # would conflict in the Sector Agent
    assert by["wider"].related_sectors == ["Commercial Banks", "Cement"]
    assert by["delisted"].related_tickers == []  # not an active universe ticker


def test_citations_match_items() -> None:
    ev = _ev([row("a1", CUTOFF - timedelta(days=2), ["Cement"])])
    (item,), (cite,) = ev.items, ev.citations
    assert item.source_citation_id == cite.source_id == "news-a1"
    assert cite.source_name == "Dawn"
    assert cite.published_at == CUTOFF - timedelta(days=2)
    assert cite.retrieved_at == RETRIEVED
    assert item.sentiment_score == Decimal("0.4124")


def test_publisher_names() -> None:
    assert (
        news.publisher("https://tribune.com.pk/story/1", "x") == "The Express Tribune"
    )
    assert news.publisher("https://www.nation.com.pk/a", "x") == "The Nation"
    assert news.publisher(None, "news_rss_articles") == "news_rss_articles"


def test_output_fits_the_sector_agent() -> None:
    """The evidence passes SectorAgentInput and links in the Sector Agent."""
    t = CUTOFF - timedelta(days=1)
    ev = _ev(
        [
            row("c", t, ["Cement"], related_tickers=["LUCK"]),
            row("cb", t, ["Cement", "Commercial Banks"], related_tickers=["LUCK"]),
        ]
    )
    companies = [
        {
            "ticker": tk,
            "company_name": tk,
            "sector": sector,
            "source_citation_ids": [f"co-{tk}"],
        }
        for tk, sector in [
            ("HBL", "Commercial Banks"),
            ("OGDC", "Oil & Gas Exploration"),
            ("LUCK", "Cement"),
            ("FFC", "Fertilizer"),
            ("SYS", "Technology & Communication"),
            ("NML", "Textile"),
        ]
    ]
    company_cites = [
        {
            "source_id": f"co-{c['ticker']}",
            "source_name": "psx",
            "retrieved_at": RETRIEVED,
        }
        for c in companies
    ]
    inp = SectorAgentInput(
        as_of_date=AS_OF,
        companies=companies,
        news_sentiment=ev.items,
        source_citations=[*company_cites, *ev.citations],
    )
    _, allowed, warnings = SectorAnalysisAgent._prepare_evidence(inp)
    assert {"news-c", "news-cb"} <= allowed["Cement"]
    assert "news-cb" in allowed["Commercial Banks"]
    assert not any("conflicted" in w for w in warnings)


def test_universe_ticker_sectors_reads_active_companies() -> None:
    universe = Path(news.__file__).resolve().parents[2] / "universe" / "psx_v1.yaml"
    mapping = news.universe_ticker_sectors(universe)
    assert mapping["LUCK"] == "Cement" and "ENGRO" not in mapping and len(mapping) == 18
