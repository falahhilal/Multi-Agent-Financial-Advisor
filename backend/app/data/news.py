"""Point-in-time news evidence for the Sector Analysis Agent.

Reads the ``news_ticker_tags`` dataset (``news/tags/tags-v1/tags.parquet`` on
the private HF dataset; built by ``jobs/news_tags.py``) and returns, for one
``as_of_date``, the ``NewsSentimentItem`` list and ``SourceCitation`` list
that go into ``SectorAgentInput``.

Point in time (CLAUDE.md Rule 6): an article is visible only if its
``first_public_at`` is before the **start** of the as-of day in Pakistan
time, so a run dated D never sees news first published on D or later.

Which articles: distinct articles (``is_primary``) with a FinBERT score,
first public in the ``lookback_days`` before the cutoff, that are about the
market or name a sector in the headline, and that are tagged with at least
one universe sector. Tags are by mention, because headline tags alone cover
almost nothing (0-2 articles a month): most items are daily market reports,
whose sentiment is the market's mood. The headline shows the Sector Agent
which is which. At most ``per_sector`` of the most recent articles are kept
per sector.

The Sector Agent drops an item whose ticker sectors differ from its sector
tags, so tickers are passed only when their sectors are exactly the item's
sectors; otherwise only the sector tags are passed.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from app.schemas.common import SourceCitation
from app.schemas.market_view import SectorName
from app.schemas.sector import NewsSentimentItem

HF_REPO = "fyp-psx-advisor/fyp-data"
TAGS_PATH = "news/tags/tags-v1/tags.parquet"
PKT = timezone(timedelta(hours=5))
SECTORS: tuple[SectorName, ...] = (
    "Commercial Banks",
    "Oil & Gas Exploration",
    "Cement",
    "Fertilizer",
    "Technology & Communication",
    "Textile",
)
COLUMNS = (
    "source_dataset",
    "article_id",
    "url",
    "title",
    "first_public_at",
    "related_tickers",
    "related_sectors",
    "title_sectors",
    "market_relevant",
    "is_primary",
    "sentiment_label",
    "sentiment_score",
)
PUBLISHERS = {
    "dawn.com": "Dawn",
    "tribune.com.pk": "The Express Tribune",
    "brecorder.com": "Business Recorder",
    "nation.com.pk": "The Nation",
    "aaj.tv": "Aaj News",
    "thefinancialdaily.com": "The Financial Daily",
    "propakistani.pk": "ProPakistani",
    "pakistangulfeconomist.com": "Pakistan & Gulf Economist",
}


@dataclass(frozen=True)
class NewsEvidence:
    items: list[NewsSentimentItem]
    citations: list[SourceCitation]
    cutoff: datetime  # articles first public strictly before this
    window_start: datetime
    counts: dict[str, int] = field(default_factory=dict)


def download_news_tags(revision: str | None = None) -> Path:
    """Fetch tags.parquet from the private HF dataset (needs HF_TOKEN).

    Pass a ``revision`` to pin the exact data a run used (Rule 4).
    """
    from huggingface_hub import hf_hub_download

    return Path(
        hf_hub_download(
            HF_REPO,
            TAGS_PATH,
            repo_type="dataset",
            revision=revision,
            token=os.environ.get("HF_TOKEN"),
        )
    )


def read_news_tags(path: Path) -> list[dict[str, Any]]:
    import pyarrow.parquet as pq

    rows: list[dict[str, Any]] = pq.read_table(path, columns=list(COLUMNS)).to_pylist()
    return rows


def cutoff_for(as_of_date: date) -> datetime:
    """Start of the as-of day in Pakistan time, in UTC."""
    return datetime.combine(as_of_date, time.min, tzinfo=PKT).astimezone(timezone.utc)


def publisher(url: str | None, source_dataset: str) -> str:
    host = urlsplit(url or "").hostname or ""
    for domain, name in PUBLISHERS.items():
        if host == domain or host.endswith("." + domain):
            return name
    return host or source_dataset


def _aware(ts: datetime) -> datetime:
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def news_evidence(
    rows: Iterable[Mapping[str, Any]],
    as_of_date: date,
    *,
    retrieved_at: datetime,
    ticker_sectors: Mapping[str, str],
    lookback_days: int = 30,
    per_sector: int = 15,
) -> NewsEvidence:
    """News the Sector Agent may see on ``as_of_date``.

    ``ticker_sectors`` maps universe tickers to their sector
    (``backend/universe/psx_v1.yaml``); ``retrieved_at`` is when this run
    read the dataset.
    """
    cutoff = cutoff_for(as_of_date)
    start = cutoff - timedelta(days=lookback_days)
    counts = {"rows": 0, "in_window": 0, "no_sector": 0, "kept": 0}
    candidates: list[tuple[datetime, Mapping[str, Any], list[SectorName]]] = []
    for r in rows:
        counts["rows"] += 1
        if not r["is_primary"] or r["sentiment_label"] is None or not r["title"]:
            continue
        if r["first_public_at"] is None:  # cannot be placed in time
            counts["no_date"] = counts.get("no_date", 0) + 1
            continue
        ts = _aware(r["first_public_at"])
        if not (start <= ts < cutoff):
            continue
        if not (r["market_relevant"] or r["title_sectors"]):
            continue
        counts["in_window"] += 1
        sectors = [s for s in SECTORS if s in (r["related_sectors"] or [])]
        if not sectors:
            counts["no_sector"] += 1
            continue
        candidates.append((ts, r, sectors))

    # most recent first; per sector keep the newest per_sector articles
    candidates.sort(key=lambda c: (c[0], c[1]["article_id"]), reverse=True)
    taken: dict[str, int] = dict.fromkeys(SECTORS, 0)
    chosen: list[tuple[datetime, Mapping[str, Any], list[SectorName]]] = []
    for ts, r, sectors in candidates:
        if any(taken[s] < per_sector for s in sectors):
            chosen.append((ts, r, sectors))
            for s in sectors:
                taken[s] += 1

    items: list[NewsSentimentItem] = []
    citations: list[SourceCitation] = []
    for ts, r, sectors in sorted(chosen, key=lambda c: (c[0], c[1]["article_id"])):
        cid = f"news-{r['article_id']}"
        tickers = sorted(t for t in r["related_tickers"] or [] if t in ticker_sectors)
        if {ticker_sectors[t] for t in tickers} != set(sectors):
            tickers = []
        items.append(
            NewsSentimentItem(
                news_id=r["article_id"],
                headline=r["title"],
                published_at=ts.astimezone(PKT).date(),
                sentiment_label=r["sentiment_label"],
                sentiment_score=Decimal(str(round(float(r["sentiment_score"]), 4))),
                related_tickers=tickers,
                related_sectors=list(sectors),
                source_citation_id=cid,
            )
        )
        citations.append(
            SourceCitation(
                source_id=cid,
                source_name=publisher(r["url"], r["source_dataset"]),
                url=r["url"],
                published_at=ts,
                retrieved_at=retrieved_at,
            )
        )
    counts["kept"] = len(items)
    counts.update({f"kept_{s}": taken[s] for s in SECTORS})
    return NewsEvidence(items, citations, cutoff, start, counts)


def universe_ticker_sectors(universe_file: Path) -> dict[str, str]:
    """Active companies' ticker -> sector from the universe file (Rule 10)."""
    import yaml

    uni = yaml.safe_load(universe_file.read_text(encoding="utf-8"))
    companies: Sequence[Mapping[str, Any]] = uni["companies"]
    return {str(c["ticker"]): str(c["sector"]) for c in companies}
