"""Tests for backend/jobs/news_tags.py (real rules file, fake data, no network)."""

from __future__ import annotations

import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/

from jobs import common, news_finbert, news_tags  # noqa: E402

RULES = news_tags.load_rules()
T = datetime(2024, 3, 1, tzinfo=timezone.utc)


def _tag(text: str) -> tuple[list[str], list[str], bool]:
    return news_tags.tag(text, RULES)


def test_rules_cover_the_universe_and_every_finbert_source() -> None:
    assert RULES.universe == "psx_v1"
    assert len(RULES.ticker_sector) == 19  # 18 companies + ENGRO (historical)
    assert set(news_tags.PRIORITY) == set(news_finbert.SOURCES)


@pytest.mark.parametrize(
    ("text", "tickers"),
    [
        ("Habib Bank Ltd posts record profit", ["HBL"]),
        ("HBL and UBL lead banking gains", ["HBL", "UBL"]),
        ("OGDCL and Pakistan Petroleum Limited rose", ["OGDC", "PPL"]),
        ("Lucky Cement and D.G. Khan Cement despatches", ["DGKC", "LUCK"]),
        ("Fauji Fertilizer Company declares dividend", ["FFC"]),
        ("Engro Fertilisers and Fatima Fertilizer", ["EFERT", "FATIMA"]),
        ("Systems Ltd and NetSol shares climb", ["NETSOL", "SYS"]),
        ("Nishat Mills, Nishat Chunian and Gul Ahmed", ["GATM", "NCL", "NML"]),
        ("Mari Energies output rises", ["MARI"]),
        ("Engro Corp to restructure", ["ENGRO"]),
    ],
)
def test_company_names_and_tickers(text: str, tickers: list[str]) -> None:
    assert _tag(text)[0] == tickers


@pytest.mark.parametrize(
    "text",
    [
        "Habib Bank AG Zurich opens branch",  # a different bank
        "Habib Metropolitan Bank results",  # a different bank
        "Fauji Fertilizer Bin Qasim profit",  # FFBL, not FFC
        "United Bank of Switzerland",  # not UBL
        "Good luck to the team",  # 'luck' is not LUCK
        "the hbl league",  # tickers match in capitals only
        "Mari is a hill station",  # 'Mari' alone is not MARI
    ],
)
def test_false_friends_are_not_tagged(text: str) -> None:
    assert _tag(text)[0] == []


def test_ticker_in_a_shouted_line_is_ignored() -> None:
    assert _tag("BEST OF LUCK FOR THE BUDGET\nShares rose.")[0] == []
    assert _tag("Cartoon\nLUCK rose 3pc on the PSX.")[0] == ["LUCK"]


def test_sectors_and_market() -> None:
    tickers, sectors, market = _tag("Cement despatches fell; urea offtake rose")
    assert (tickers, sectors, market) == ([], ["Cement", "Fertilizer"], False)
    assert _tag("The banking sector led the KSE-100 higher")[1:] == (
        ["Commercial Banks"],
        True,
    )
    assert _tag("IT exports grew 20pc")[1] == ["Technology & Communication"]
    assert _tag("it sector was quiet")[1] == []  # IT in capitals only
    assert _tag("LUCK gained")[1:] == (["Cement"], True)  # company implies sector
    assert _tag("Cricket team wins")[1:] == ([], False)


FAKE: dict[str, list[dict[str, Any]]] = {
    "news_nation_archive": [
        {
            "article_id": "x1",
            "url": "https://n/x1",
            "title": "PSX: Lucky Cement gains",
            "body": "Cement stocks rose.",
            "language": "en",
            "status": "ok",
            "published_at": T,
            "first_public_at": T,
        },
        {
            "article_id": "x9",
            "url": "https://n/x9",
            "title": "Redirected",
            "body": "Other story",
            "language": "en",
            "status": "redirected",
            "published_at": T,
            "first_public_at": T,
        },
    ],
    "news_gdelt_fulltext": [],
    "news_rss_articles": [
        {
            "article_id": "x1",
            "url": "https://n/x1",
            "title": "PSX: Lucky Cement gains",
            "body": None,
            "language": "en",
            "published_at": T,
        },
        {
            "article_id": "r2",
            "url": "https://r/2",
            "title": "Team wins cup",
            "body": "Sport.",
            "language": "en",
            "published_at": T,
        },
    ],
    "news_aaj_psx_archive": [],
    "news_gdelt_index": [],
}


def test_run_tags_dedupes_and_joins_scores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(news_tags, "DATA_DIR", tmp_path)
    monkeypatch.setattr(common, "MANIFEST_DIR", tmp_path / "manifests")
    score = {
        "source_dataset": "news_nation_archive",
        "article_id": "x1",
        "label": "positive",
        "score_positive": 0.8,
        "score_negative": 0.15,
    }
    monkeypatch.setattr(news_finbert, "_load_existing", lambda upload: [score])
    assert news_tags.run(upload=False, load=FAKE.__getitem__, rules=RULES) == 0

    root = tmp_path / "news" / "tags" / RULES.version
    rows = {
        (r["source_dataset"], r["article_id"]): r
        for r in pq.read_table(root / "tags.parquet").to_pylist()
    }
    assert set(rows) == {
        ("news_nation_archive", "x1"),
        ("news_rss_articles", "x1"),
        ("news_rss_articles", "r2"),
    }  # the redirected page is skipped
    nation = rows[("news_nation_archive", "x1")]
    assert nation["related_tickers"] == ["LUCK"]
    assert nation["related_sectors"] == ["Cement"]
    assert nation["title_tickers"] == ["LUCK"] and nation["title_sectors"] == ["Cement"]
    assert nation["market_relevant"] and nation["is_primary"]
    assert nation["sentiment_label"] == "positive"
    assert nation["sentiment_score"] == pytest.approx(0.65)
    assert nation["first_public_at"] == T
    assert rows[("news_rss_articles", "x1")]["is_primary"] is False  # same story
    sport = rows[("news_rss_articles", "r2")]
    assert not sport["market_relevant"] and sport["sentiment_label"] is None

    with (root / "articles_by_ticker_year.csv").open() as fh:
        assert list(csv.DictReader(fh)) == [
            {
                "ticker": "LUCK",
                "sector": "Cement",
                "year": "2024",
                "articles": "1",
                "in_headline": "1",
            }
        ]
    with (root / "spotcheck_blind.csv").open() as fh:
        blind = list(csv.DictReader(fh))
    with (root / "spotcheck_key.csv").open() as fh:
        key = list(csv.DictReader(fh))
    # only the market article with body text is a candidate; sport is not
    assert [r["article_id"] for r in blind] == ["x1"]
    assert "finbert_label" not in blind[0] and blind[0]["human_label"] == ""
    assert blind[0]["excerpt"] == "Cement stocks rose."
    assert key == [
        {"sample_id": "S01", "finbert_label": "positive", "finbert_prob": "0.8"}
    ]
    m = json.loads((tmp_path / "manifests" / "news_ticker_tags.json").read_text())
    assert m["row_count"] == 3
    assert m["extra"]["last_run"]["primary_articles"] == 2
    assert (
        m["extra"]["last_run"]["sources"]["news_nation_archive"]["excluded_not_ok"] == 1
    )


def test_rules_must_match_the_universe(tmp_path: Path) -> None:
    cfg = tmp_path / "tags.yaml"
    cfg.write_text(
        "version: t\nuniverse: psx_v1\ncompanies:\n  HBL: {symbol: true, names: [x]}\n"
        "sectors: {}\nmarket: [PSX]\n"
    )
    with pytest.raises(ValueError, match="must match the universe"):
        news_tags.load_rules(cfg)
