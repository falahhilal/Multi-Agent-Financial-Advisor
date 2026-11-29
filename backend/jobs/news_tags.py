"""Company and sector tags for every news article -> dataset ``news_ticker_tags``.

Reads the same news datasets as ``jobs.news_finbert`` (read-only), finds
which universe companies and sectors each article mentions, and joins the
FinBERT score, so the Sector Analyst can use market news per company and
sector. Rules are in ``jobs/config/news_tags.yaml`` (version ``tags-v1``);
the companies and sectors come from ``backend/universe/psx_v1.yaml``, which
this job only reads.

Per article (``source_dataset`` + ``article_id``):

* ``related_tickers``: universe tickers named in the title or text, by
  ticker in capitals or by company name. Ticker symbols are ignored in lines
  written mostly in capitals (cartoon captions, shouted headlines).
* ``related_sectors``: the sectors of those tickers, plus sectors named by
  keyword ("cement", "fertiliser", ...).
* ``title_tickers`` and ``title_sectors``: the same, from the headline only.
  Daily market reports name many companies in passing, so a ticker in
  ``related_tickers`` often means "mentioned"; one in ``title_tickers``
  means the article is about it.
* ``market_relevant``: names the PSX, the KSE indices, the stock market, or a
  universe company.
* ``is_primary``: one row per ``article_id`` across datasets, preferring the
  dataset with the fullest text, so the same story is not counted twice.
* ``sentiment_label`` and ``sentiment_score`` (positive minus negative
  probability, -1 to 1) from the FinBERT scores, when the row was scored.
* ``first_public_at``: the point-in-time key (CLAUDE.md Rule 6).

Also writes the FinBERT hand spot-check sheet: 20 articles per FinBERT label,
drawn only from market-relevant primary articles with body text (what the
Sector Analyst will use), shuffled, with no FinBERT output
(``spotcheck_blind.csv``); the answers are in ``spotcheck_key.csv``.

Run from ``backend/`` after ``jobs.news_finbert``::

    python -m jobs.news_tags            # tag everything, upload
    python -m jobs.news_tags --no-upload
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import logging
import re
import shutil
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from jobs import news_finbert
from jobs.common import DATA_DIR, git_info, upload_to_hf, write_manifest

log = logging.getLogger("jobs.news_tags")

STREAM = "news"
DATASET = "ticker_tags"
BACKEND = Path(__file__).resolve().parents[1]
CONFIG = BACKEND / "jobs" / "config" / "news_tags.yaml"
UNIVERSE = BACKEND / "universe" / "psx_v1.yaml"
CAPS_LINE = 0.8  # share of capital letters above which a line counts as shouted

#: which dataset's copy of an article to keep when it appears in several
PRIORITY = (
    "news_nation_archive",
    "news_gdelt_fulltext",
    "news_rss_articles",
    "news_aaj_psx_archive",
    "news_gdelt_index",
)

NOTES = (
    "Universe companies and sectors mentioned in each news article, matched "
    "by rules in jobs/config/news_tags.yaml (tag_rules column), with the "
    "FinBERT score joined (sentiment_score = P(positive) - P(negative)). "
    "Tags are keyword matches, not entity linking: a company named only in "
    "passing is tagged too. is_primary keeps one row per article across "
    "datasets. Use first_public_at as the point-in-time key. FinBERT labels "
    "are an unvalidated proxy until the hand spot-check is done."
)

_TS = pa.timestamp("s", tz="UTC")
TAG_SCHEMA = pa.schema(
    [
        ("source_dataset", pa.string()),
        ("article_id", pa.string()),
        ("url", pa.string()),
        ("title", pa.string()),
        ("first_public_at", _TS),
        ("input_kind", pa.string()),  # what the tags were matched on
        ("related_tickers", pa.list_(pa.string())),
        ("related_sectors", pa.list_(pa.string())),
        ("title_tickers", pa.list_(pa.string())),
        ("title_sectors", pa.list_(pa.string())),
        ("market_relevant", pa.bool_()),
        ("is_primary", pa.bool_()),
        ("sentiment_label", pa.string()),
        ("sentiment_score", pa.float32()),
        ("finbert_run", pa.string()),
        ("tag_rules", pa.string()),
    ]
)


@dataclass(frozen=True)
class Rules:
    version: str
    universe: str
    ticker_sector: dict[str, str]
    symbols: dict[str, re.Pattern[str]]
    names: dict[str, re.Pattern[str]]
    sectors: dict[str, re.Pattern[str]]
    market: re.Pattern[str]


def _words(patterns: Iterable[str]) -> re.Pattern[str]:
    return re.compile(
        r"(?<![\w&])(?:" + "|".join(patterns) + r")(?![\w&])", re.IGNORECASE
    )


def load_rules(config: Path = CONFIG, universe: Path = UNIVERSE) -> Rules:
    cfg = yaml.safe_load(config.read_text(encoding="utf-8"))
    uni = yaml.safe_load(universe.read_text(encoding="utf-8"))
    if cfg["universe"] != uni["version"]:
        raise ValueError(f"tag rules are for {cfg['universe']}, not {uni['version']}")
    ticker_sector = {
        c["ticker"]: c["sector"]
        for c in uni["companies"] + uni.get("historical_companies", [])
    }
    if set(cfg["companies"]) != set(ticker_sector):
        raise ValueError(
            "news_tags.yaml companies must match the universe: "
            f"missing {sorted(set(ticker_sector) - set(cfg['companies']))}, "
            f"extra {sorted(set(cfg['companies']) - set(ticker_sector))}"
        )
    unknown = set(cfg["sectors"]) - set(ticker_sector.values())
    if unknown:
        raise ValueError(f"news_tags.yaml has sectors not in the universe: {unknown}")
    return Rules(
        version=cfg["version"],
        universe=uni["version"],
        ticker_sector=ticker_sector,
        symbols={
            t: re.compile(rf"(?<![A-Za-z0-9]){re.escape(t)}(?![A-Za-z0-9])")
            for t, c in cfg["companies"].items()
            if c.get("symbol")
        },
        names={t: _words(c["names"]) for t, c in cfg["companies"].items()},
        sectors={s: _words(p) for s, p in cfg["sectors"].items()},
        market=_words(cfg["market"]),
    )


def _shouted(line: str) -> bool:
    letters = [c for c in line if c.isalpha()]
    return (
        len(letters) >= 4
        and sum(c.isupper() for c in letters) / len(letters) >= CAPS_LINE
    )


def tag(text: str, rules: Rules) -> tuple[list[str], list[str], bool]:
    """(tickers, sectors, market_relevant) for one article's text."""
    calm = "\n".join(line for line in text.splitlines() if not _shouted(line))
    tickers = sorted(
        t
        for t in rules.ticker_sector
        if rules.names[t].search(text)
        or (t in rules.symbols and rules.symbols[t].search(calm))
    )
    sectors = {rules.ticker_sector[t] for t in tickers}
    sectors.update(s for s, pat in rules.sectors.items() if pat.search(text))
    market = bool(tickers) or bool(rules.market.search(text))
    return tickers, sorted(sectors), market


def _scores(upload: bool) -> dict[tuple[str, str], dict[str, Any]]:
    rows = news_finbert._load_existing(upload)
    return {(r["source_dataset"], r["article_id"]): r for r in rows}


def _write_csv(path: Path, header: list[str], rows: Iterable[list[Any]]) -> None:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    path.write_text(buf.getvalue(), encoding="utf-8")


def run(
    *,
    upload: bool,
    load: Callable[[str], list[dict[str, Any]]] | None = None,
    rules: Rules | None = None,
) -> int:
    started = datetime.now(timezone.utc).replace(microsecond=0)
    run_id = started.strftime("%Y%m%dT%H%M%SZ")
    rules = rules or load_rules()
    load = load or news_finbert.load_source
    scores = _scores(upload)
    local_root = DATA_DIR / "news" / "tags" / rules.version
    hf_prefix = f"news/tags/{rules.version}"

    out: list[dict[str, Any]] = []
    texts: dict[tuple[str, str], str] = {}  # spot-check candidates' inputs
    stats: dict[str, dict[str, int]] = {}
    for dataset in PRIORITY:
        st: Counter[str] = Counter()
        seen: set[str] = set()
        for r in load(dataset):
            st["rows"] += 1
            if r["article_id"] in seen:
                st["duplicate_rows"] += 1
                continue
            seen.add(r["article_id"])
            if r.get("status", "ok") != "ok":
                st["excluded_not_ok"] += 1
                continue
            built = news_finbert.build_input(r["title"], r["body"])
            if built is None:
                st["excluded_empty"] += 1
                continue
            title = (r["title"] or "").strip()
            full = f"{title}\n{(r['body'] or '').strip()}"  # whole body, not cut
            tickers, sectors, market = tag(full, rules)
            if market and built[1] == "title+body":
                texts[(dataset, r["article_id"])] = built[0]
            t_tickers, t_sectors, _ = tag(title, rules)
            sc = scores.get((dataset, r["article_id"]))
            out.append(
                {
                    "source_dataset": dataset,
                    "article_id": r["article_id"],
                    "url": r.get("url"),
                    "title": title or None,
                    "first_public_at": r.get("first_public_at") or r["published_at"],
                    "input_kind": built[1],
                    "related_tickers": tickers,
                    "related_sectors": sectors,
                    "title_tickers": t_tickers,
                    "title_sectors": t_sectors,
                    "market_relevant": market,
                    "is_primary": False,
                    "sentiment_label": sc["label"] if sc else None,
                    "sentiment_score": (
                        round(sc["score_positive"] - sc["score_negative"], 4)
                        if sc
                        else None
                    ),
                    "finbert_run": news_finbert.RUN_NAME if sc else None,
                    "tag_rules": rules.version,
                }
            )
            st["tagged"] += 1
            st["with_tickers"] += bool(tickers)
            st["with_title_tickers"] += bool(t_tickers)
            st["market_relevant"] += market
            st["scored"] += sc is not None
        stats[dataset] = dict(st)
        log.info("%s: %s", dataset, dict(st))

    primary: set[str] = set()
    for row in out:  # rows are in PRIORITY order
        if row["article_id"] not in primary:
            primary.add(row["article_id"])
            row["is_primary"] = True
    out.sort(key=lambda r: (r["source_dataset"], r["article_id"]))

    local_root.mkdir(parents=True, exist_ok=True)
    t_path = local_root / "tags.parquet"
    pq.write_table(
        pa.Table.from_pylist(out, schema=TAG_SCHEMA), t_path, compression="zstd"
    )
    mentioned: Counter[tuple[str, str]] = Counter()
    headlined: Counter[tuple[str, str]] = Counter()
    for row in out:
        if row["is_primary"] and row["first_public_at"]:
            year = row["first_public_at"].strftime("%Y")
            mentioned.update((t, year) for t in row["related_tickers"])
            headlined.update((t, year) for t in row["title_tickers"])
    c_path = local_root / "articles_by_ticker_year.csv"
    _write_csv(
        c_path,
        ["ticker", "sector", "year", "articles", "in_headline"],
        [
            [t, rules.ticker_sector[t], y, n, headlined[(t, y)]]
            for (t, y), n in sorted(mentioned.items())
        ],
    )
    prim = [r for r in out if r["is_primary"]]
    pool = [
        {**scores[k], "source_dataset": k[0], "article_id": k[1]}
        for r in prim
        if (k := (r["source_dataset"], r["article_id"])) in texts and k in scores
    ]
    blind, answer_key = news_finbert.spotcheck_rows(pool, texts)
    b_path = local_root / "spotcheck_blind.csv"
    _write_csv(
        b_path,
        [
            "sample_id",
            "source_dataset",
            "article_id",
            "title",
            "excerpt",
            "human_label",
        ],
        blind,
    )
    k_path = local_root / "spotcheck_key.csv"
    _write_csv(k_path, ["sample_id", "finbert_label", "finbert_prob"], answer_key)
    summary = {
        "run_id": run_id,
        "started_at": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git": git_info(),
        "tag_rules": rules.version,
        "universe": rules.universe,
        "finbert_run": news_finbert.RUN_NAME,
        "rows": len(out),
        "primary_articles": len(prim),
        "primary_market_relevant": sum(r["market_relevant"] for r in prim),
        "primary_with_tickers": sum(bool(r["related_tickers"]) for r in prim),
        "primary_with_title_tickers": sum(bool(r["title_tickers"]) for r in prim),
        "primary_scored": sum(r["sentiment_label"] is not None for r in prim),
        "articles_per_ticker": dict(
            Counter(t for r in prim for t in r["related_tickers"])
        ),
        "articles_per_sector": dict(
            Counter(s for r in prim for s in r["related_sectors"])
        ),
        "sources": stats,
    }
    runlog = local_root / "runs" / f"run-{run_id}.json"
    runlog.parent.mkdir(parents=True, exist_ok=True)
    runlog.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    log.info("run %s: %s", run_id, {k: summary[k] for k in list(summary)[5:10]})

    files = [t_path, c_path, b_path, k_path, runlog]
    revision = None
    if upload:
        with tempfile.TemporaryDirectory(prefix="tags_upload_") as tmp:
            for f in files:
                dest = Path(tmp) / f.relative_to(local_root)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dest)
            revision = upload_to_hf(
                tmp,
                f"{hf_prefix}/",
                stream=STREAM,
                commit_message=f"{hf_prefix}: run {run_id} ({len(out)} rows)",
            )
    dates = [r["first_public_at"] for r in out if r["first_public_at"]]
    write_manifest(
        stream=STREAM,
        dataset=DATASET,
        source=f"jobs/config/news_tags.yaml ({rules.version}) over "
        + ", ".join(PRIORITY),
        fetch_mode="reproducible",
        row_count=len(out),
        file_count=len(files),
        date_range=(min(dates), max(dates)) if dates else None,
        hf_path=f"{hf_prefix}/" if upload else None,
        hf_revision=revision,
        notes=NOTES,
        extra={"last_run": summary},
        files=files,
        warnings=[
            "FinBERT labels are an unvalidated proxy until the hand spot-check is done"
        ],
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--no-upload", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    return run(upload=not args.no_upload)


if __name__ == "__main__":
    sys.exit(main())
