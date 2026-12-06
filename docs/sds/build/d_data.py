"""Section 5.1: logical data model of the actual (file-based) stores."""

from sdskit import Diagram, entity, rel

NO_DB = ("No RDBMS: entities are Parquet/CSV files on the HF dataset, YAML in git, Chroma records and "
         "RunResult JSON. Keys and links are enforced by job code and Pydantic validators, not by a DBMS.")
ER_LEGEND = [("backend", "entity"), ("focal", "central entity"), ("optional", "derived / no own file")]


def d04() -> Diagram:
    d = Diagram(
        "erd-overview", 1280, 720,
        "Logical data model: overview",
        "Overview of the eight main persisted entities of the advisor — company universe, prices, news "
        "articles and tags, macro observations, SBP chunks, vector records and run results — and how they "
        "link by key.",
        "SDS §5.1 · ER / data model",
        subtitle="The system has no database. This model shows the entities the code actually reads and "
                 "writes, where each one is stored, and the keys that link them.",
        caption="Figure 5.1 — Logical data model overview. # marks a key column, → marks a column that "
                "refers to another entity's key. N..M links are list-valued columns, not junction tables. "
                "Detail per domain: Figures 5.1a–5.1d.",
        status="Status: implemented as files. " + NO_DB,
        evidence=["backend/universe/psx_v1.yaml", "backend/jobs/company_schemas.py",
                  "backend/jobs/news_common.py", "backend/jobs/news_tags.py", "backend/jobs/macro_*.py",
                  "backend/jobs/macro_sbp_documents.py", "backend/app/rag/store.py", "backend/app/schemas/run.py"],
    )
    rel(d, [(280, 160), (360, 160)], "1", "0..1", label=None)
    rel(d, [(620, 160), (700, 160)], "N", "M", label=None)
    rel(d, [(940, 160), (1000, 160)], "1", "N", label=None)
    rel(d, [(600, 470), (680, 470)], "1", "1", label=None)
    rel(d, [(1060, 420), (1060, 320), (820, 320), (820, 218)], "N", "M", label="allocates", label_seg=1)
    entity(d, 40, 96, 240, "NewsArticle", [("# article_id", "sha256[:16]"), ("url", "string"),
           ("title", "string"), ("first_public_at", "ts utc")], note="HF NEWS/ · 5 SETS")
    entity(d, 360, 96, 260, "NewsTag", [("# source_dataset", "string"), ("# → article_id", "string"),
           ("related_tickers", "list → ticker"), ("related_sectors", "list"), ("sentiment_label", "finbert"),
           ("is_primary", "bool")], note="HF NEWS/TAGS")
    entity(d, 700, 96, 240, "Company", [("# ticker", "string"), ("name", "string"), ("sector", "1 of 6"),
           ("listed_from / to", "date | null")], focal=True, note="git: psx_v1.yaml")
    entity(d, 1000, 96, 240, "DailyOHLCV", [("# → ticker", "string"), ("# trade_date", "date"),
           ("open, high, low, close", "decimal"), ("volume", "int")], note="HF COMPANY/")
    entity(d, 40, 420, 240, "MacroObservation", [("# series_key", "string"), ("# observation_date", "date"),
           ("value", "float64"), ("published_at", "ts | null")], note="HF MACRO/")
    entity(d, 360, 420, 240, "SbpChunk", [("# chunk_id", "string"), ("doc_id", "type:date"),
           ("published_at", "ts | null"), ("text", "string")], note="HF MACRO/SBP")
    entity(d, 680, 420, 240, "VectorRecord", [("# → chunk_id", "string"), ("embedding", "float[384]"),
           ("published_at_ts", "int"), ("namespace", "macro_sbp")], note="local Chroma")
    entity(d, 1000, 420, 240, "RunResult", [("# run_id", "uuid hex"), ("as_of_date", "date"),
           ("status", "enum"), ("allocations[].ticker", "→ ticker")], note="JSON · PIPELINE_RUNS/")
    d.tag_text(160, 588, "standalone time series;", anchor="middle", size=8, layer="top")
    d.tag_text(160, 600, "read latest value as of a date", anchor="middle", size=8, layer="top")
    d.legend(ER_LEGEND)
    return d


def d04a() -> Diagram:
    d = Diagram(
        "erd-company-data", 1280, 760,
        "Data model: company and reference data",
        "Entities of the company stream — universe, company, sector, daily prices, corporate actions, "
        "fundamentals, sector mapping and dataset manifests — with their keys and cardinalities.",
        "SDS §5.1a · ER / data model",
        subtitle="Falah's company stream (HF company/) and the universe file in git. Prices, actions and "
                 "fundamentals are partitioned per ticker (ticker=X/*.parquet).",
        caption="Figure 5.1a — Company and reference data. Corporate actions and fundamentals carry no "
                "publication date yet, so point-in-time reads exclude them (jobs/company_ingest.py).",
        status="Status: implemented as files. " + NO_DB,
        evidence=["backend/universe/psx_v1.yaml", "backend/app/quant/universe.py",
                  "backend/jobs/company_schemas.py", "backend/jobs/company_ingest.py",
                  "backend/jobs/company_aux_ingest.py", "backend/jobs/company_sector_mapping.py",
                  "backend/jobs/common.py"],
    )
    rel(d, [(320, 150), (440, 150), (440, 290), (520, 290)], "1", "1..*", label="lists", label_seg=0)
    rel(d, [(320, 334), (520, 334)], "1", "1..*", label="groups")
    rel(d, [(760, 290), (830, 290), (830, 160), (900, 160)], "1", "0..*", label="prices", label_seg=1, side="right")
    rel(d, [(760, 360), (900, 360)], "1", "0..*", label="actions")
    rel(d, [(760, 412), (840, 412), (840, 548), (900, 548)], "1", "0..*", label="statements",
        label_seg=1, side="left")
    rel(d, [(640, 436), (640, 520)], "1", "1", label="mapped as", side="right")
    entity(d, 80, 96, 240, "Universe", [("# version", "psx_v1"), ("companies[]", "18 rows"),
           ("historical_companies[]", "ENGRO"), ("cash", "CASH")], note="GIT YAML")
    entity(d, 80, 300, 240, "Sector", [("# name", "1 of 6")], note="literal")
    entity(d, 520, 260, 240, "Company", [("# ticker", "string"), ("name", "string"), ("→ sector", "string"),
           ("board_lot", "int | null"), ("listed_from", "date | null"), ("listed_to", "date | null"),
           ("data_available", "bool")], focal=True)
    entity(d, 900, 72, 300, "DailyOHLCV", [("# → ticker", "string"), ("# trade_date", "date"),
           ("open, high, low, close", "decimal > 0"), ("volume", "int ≥ 0"), ("adjusted_close", "null (todo)"),
           ("dividend", "decimal | null"), ("source, fetched_at", "provenance")], note="prices/")
    entity(d, 900, 280, 300, "CorporateAction", [("# → ticker", "string"), ("# action_type", "enum(5)"),
           ("# ex_date", "date"), ("announcement_date", "date | null"), ("published_at", "null (todo)"),
           ("amount_per_share", "decimal | null")], note="corporate_actions/")
    entity(d, 900, 480, 300, "CompanyFundamental", [("# → ticker", "string"), ("# statement_type", "string"),
           ("# source_item", "string"), ("# period_label", "string"), ("metric, value", "slug, decimal"),
           ("report_date", "date | null")], note="fundamentals/")
    entity(d, 520, 520, 240, "SectorMappingRow", [("# → ticker", "string"), ("universe_version", "psx_v1"),
           ("name", "string"), ("sector", "string"), ("source", "string")], note="reference/ CSV")
    entity(d, 80, 470, 240, "DatasetManifest", [("# id", "stream_dataset"), ("source, fetch_mode", "string"),
           ("fetched_at", "ts utc"), ("git_commit", "sha"), ("files[]", "path, sha256"),
           ("hf_path, hf_revision", "string")], note="1 PER DATASET")
    d.tag_text(200, 652, "describes a dataset's files,", anchor="middle", size=8, layer="top")
    d.tag_text(200, 664, "not individual rows", anchor="middle", size=8, layer="top")
    d.legend(ER_LEGEND)
    return d


def d04b() -> Diagram:
    d = Diagram(
        "erd-macro-sbp-data", 1280, 620,
        "Data model: macro series and SBP documents",
        "Entities of the macro stream — SBP EasyData, US and World Bank series, Brent, and the SBP monetary "
        "policy documents split into chunks, decisions and vector records.",
        "SDS §5.1b · ER / data model",
        subtitle="Mahrukh's macro stream (HF macro/<dataset>/). Each series dataset is one Parquet file "
                 "keyed by series and date; SBP PDFs become chunks that feed the retrieval index.",
        caption="Figure 5.1b — Macro and SBP data. SbpDocument is not stored as its own file: doc_id "
                "(\"doc_type:event_date\") is derived and repeated in chunks and decisions. Chunks whose "
                "published_at is null (MPC minutes) are indexed but never retrievable.",
        status="Status: implemented as files. " + NO_DB,
        evidence=["backend/jobs/easydata.py", "backend/jobs/macro_policy_rate.py", "backend/jobs/macro_fx.py",
                  "backend/jobs/macro_us_effr.py", "backend/jobs/macro_worldbank_wdi.py",
                  "backend/jobs/macro_brent.py", "backend/jobs/macro_sbp_documents.py",
                  "backend/app/rag/ingest/sbp_chunks.py", "backend/app/rag/store.py",
                  "backend/app/data/macro_indicators.py"],
    )
    rel(d, [(1100, 80), (1100, 52), (180, 52), (180, 80)], "0..1", "0..1", label="cross-check",
        dashed=True, label_seg=1)
    rel(d, [(920, 140), (980, 140)], "1", "0..1")
    rel(d, [(790, 222), (790, 330)], "1", "1..*", label="split into", side="right")
    rel(d, [(920, 420), (980, 420)], "1", "1")
    entity(d, 40, 80, 280, "MacroObservation", [("# series_key", "string"), ("# observation_date", "date"),
           ("value", "float64"), ("unit", "string"), ("published_at", "ts | null"),
           ("published_at_basis", "string"), ("dataset_name", "string")], note="6 EASYDATA SETS")
    entity(d, 40, 290, 280, "UsMacroObservation", [("# series_key", "string"),
           ("# observation_date", "date"), ("value", "float64"), ("unit", "string"),
           ("published_at", "ts")], note="EFFR · UST · H.10")
    entity(d, 344, 80, 260, "WdiObservation", [("# series_key", "string"), ("# observation_year", "int32"),
           ("value", "float64"), ("published_at_rule", "string")], note="World Bank")
    entity(d, 344, 230, 260, "BrentObservation", [("# period", "yyyy-mm"), ("observation_month", "date"),
           ("value", "float64"), ("source_sha256", "string")], note="Pink Sheet")
    entity(d, 660, 80, 260, "SbpDocument", [("# doc_id", "type:date"), ("doc_type", "string"),
           ("event_date", "date"), ("source_file", "pdf name")], note="derived", dashed=True)
    entity(d, 980, 80, 260, "SbpDecision", [("# → doc_id", "string"), ("decision", "string"),
           ("rate_after", "decimal"), ("change_bps", "int"), ("parse_status", "string")], note="decisions")
    entity(d, 660, 330, 260, "SbpChunk", [("# chunk_id", "sha-pNNN-cNNN"), ("→ doc_id", "string"),
           ("file_sha256", "string"), ("pdf_page", "int"), ("section_heading", "string | null"),
           ("published_at", "ts | null"), ("text", "string")], focal=True, note="chunks")
    entity(d, 980, 330, 260, "VectorRecord", [("# → chunk_id", "string"), ("embedding", "float[384]"),
           ("source_name", "SBP type date"), ("published_at_ts", "int (-1 = null)"),
           ("namespace", "macro_sbp")], note="local Chroma")
    d.tag_text(180, 456, "series are independent; the pipeline", anchor="middle", size=8, layer="top")
    d.tag_text(180, 468, "reads 12 required series_keys", anchor="middle", size=8, layer="top")
    d.legend(ER_LEGEND)
    return d


def d04c() -> Diagram:
    d = Diagram(
        "erd-news-data", 1280, 640,
        "Data model: news articles, sentiment and tags",
        "Entities of the news stream — five source article datasets sharing one article_id scheme, FinBERT "
        "sentiment scores and ticker/sector tags that link news to universe companies.",
        "SDS §5.1c · ER / data model",
        subtitle="Maryam's news stream (HF news/). All article datasets share article_id = "
                 "sha256(canonical_url)[:16]; scores and tags key on (source_dataset, article_id).",
        caption="Figure 5.1c — News data. Each source dataset is read-only once written; enrichment lives "
                "in separate datasets. is_primary picks one row when the same article appears in several "
                "sources. The Sector Agent reads only NewsTag (tags-v1).",
        status="Status: implemented as files. " + NO_DB,
        evidence=["backend/jobs/news_common.py", "backend/jobs/news_rss.py", "backend/jobs/news_gdelt.py",
                  "backend/jobs/news_gdelt_text.py", "backend/jobs/news_aaj_psx.py",
                  "backend/jobs/news_nation_archive.py", "backend/jobs/news_finbert.py",
                  "backend/jobs/news_tags.py", "backend/app/data/news.py"],
    )
    d.zone(24, 72, 1232, 172, "Source article datasets · keyed by article_id")
    rel(d, [(240, 156), (320, 156)], "1", "0..1")
    rel(d, [(320, 244), (320, 340)], "1", "0..*", label="scored", side="right")
    rel(d, [(700, 244), (700, 340)], "1", "0..*", label="tagged", side="right")
    rel(d, [(500, 410), (580, 410)], "1", "1")
    rel(d, [(860, 410), (1000, 410)], "N", "M", label="mentions")
    entity(d, 40, 100, 200, "GdeltArticle", [("# article_id", "string"), ("url", "string"),
           ("seendate", "ts utc"), ("query_sha", "string")], note="gdelt/")
    entity(d, 320, 100, 200, "GdeltFullText", [("# → article_id", "string"), ("title", "string"),
           ("first_public_at", "ts utc"), ("full_text", "string")], note="gdelt_text/")
    entity(d, 560, 100, 200, "RssArticle", [("# article_id", "string"), ("canonical_url", "string"),
           ("published_at", "ts utc"), ("feed_name", "string")], note="rss/, hourly")
    entity(d, 800, 100, 200, "AajArticle", [("# article_id", "string"), ("site_article_id", "string"),
           ("published_at", "ts utc"), ("tags", "list")], note="aaj_psx/")
    entity(d, 1040, 100, 200, "NationArticle", [("# article_id", "string"), ("url_day", "date"),
           ("first_public_at", "ts utc"), ("is_market", "bool")], note="nation/")
    entity(d, 200, 340, 300, "FinbertScore", [("# source_dataset", "string"), ("# → article_id", "string"),
           ("label", "pos | neg | neutral"), ("score_positive..neutral", "float32"),
           ("model_revision", "0bc2ac10")], note="sentiment/")
    entity(d, 580, 340, 280, "NewsTag", [("# source_dataset", "string"), ("# → article_id", "string"),
           ("related_tickers", "list → ticker"), ("related_sectors", "list"), ("sentiment_label", "string"),
           ("is_primary", "bool"), ("market_relevant", "bool")], focal=True, note="tags/tags-v1")
    entity(d, 1000, 340, 240, "Company", [("# ticker", "string"), ("sector", "1 of 6")], note="git: universe")
    d.legend(ER_LEGEND)
    return d


def d04d() -> Diagram:
    d = Diagram(
        "erd-run-record", 1280, 820,
        "Data model: recommendation run record",
        "Structure of the RunResult JSON document that one recommendation run produces: metadata, five step "
        "records, the risk constraints, the debate outcome and the portfolio with its allocation lines and "
        "audit trail.",
        "SDS §5.1d · ER / data model",
        subtitle="The run record is the only output of a run. The API returns it; the CLI demo saves it "
                 "with --out, and saved runs are copied to HF pipeline_runs/. It never contains the "
                 "questionnaire answers; the capital appears as portfolio.total_portfolio_value_pkr.",
        caption="Figure 5.1d — Run record (nested JSON, Pydantic models in backend/app/schemas). The "
                "portfolio validator enforces weights summing to exactly 100, cash ≥ min_liquidity_pct, "
                "and per-stock and per-sector caps. macro and sector outputs (0..1 each) are omitted for space.",
        status="Status: implemented. Not persisted by the API; no audit-trail table or hash chain exists "
               "(CLAUDE.md Rule 7 is planned).",
        evidence=["backend/app/schemas/run.py", "backend/app/schemas/portfolio.py",
                  "backend/app/schemas/debate.py", "backend/app/schemas/risk_profiler.py",
                  "backend/app/orchestration/pipeline.py", "backend/scripts/run_pipeline_demo.py"],
    )
    rel(d, [(500, 130), (360, 130)], "1", "1", label="metadata")
    rel(d, [(500, 220), (430, 220), (430, 370), (360, 370)], "1", "5", label="steps", label_seg=1,
        side="left")
    rel(d, [(780, 130), (940, 130)], "1", "0..1", label="risk_profile")
    rel(d, [(780, 220), (860, 220), (860, 380), (940, 380)], "1", "0..1", label="debate", label_seg=1,
        side="right")
    rel(d, [(640, 284), (640, 340)], "1", "0..1", label="portfolio", side="right")
    rel(d, [(580, 498), (580, 530), (380, 530), (380, 580)], "1", "1..*", label="allocations",
        label_seg=1)
    rel(d, [(720, 498), (720, 530), (840, 530), (840, 580)], "1", "1..*", label="audit_trail",
        label_seg=1)
    entity(d, 500, 72, 280, "RunResult", [("schema_version", "1.0"), ("status", "succeeded | failed"),
           ("as_of_date", "date"), ("failed_step", "step | null"), ("error", "string | null"),
           ("risk_profile", "0..1"), ("macro, sector", "0..1 each"), ("debate", "0..1"),
           ("portfolio", "0..1")], focal=True, note="JSON")
    entity(d, 80, 72, 280, "RunMetadata", [("# run_id", "uuid hex"), ("started_at", "ts"),
           ("finished_at", "ts"), ("git_sha", "string | null"), ("universe_version", "psx_v1"),
           ("component_versions", "map")])
    entity(d, 80, 300, 280, "StepRecord", [("step", "5 names"), ("status", "succeeded|failed|skipped"),
           ("started_at", "ts | null"), ("finished_at", "ts | null"), ("error", "string | null")],
           note="exactly 5")
    entity(d, 940, 72, 280, "RiskConstraints", [("risk_level", "3 levels"), ("max_equity_pct", "0..100"),
           ("min_liquidity_pct", "0..100"), ("max_single_stock_pct", "0..100"),
           ("max_sector_pct", "0..100"), ("time_horizon", "enum"), ("behavioral_flags", "list")])
    entity(d, 940, 300, 280, "DebateOutput", [("winning_agent", "4 values"), ("arguments[]", "1..*"),
           ("market_view", "6 sectors + overall"), ("unresolved[]", "0..*"), ("unresolved_sectors", "list"),
           ("confidence_score", "0..1")])
    entity(d, 500, 340, 280, "PortfolioOutput", [("portfolio_mode", "new | rebalance"),
           ("total_portfolio_value", "pkr"), ("tie_breaker_triggered", "bool"), ("winning_agent", "string"),
           ("metrics", "null (todo)"), ("debate_summary", "string")])
    entity(d, 240, 580, 280, "AllocationLine", [("ticker", "→ universe"), ("sector", "null for CASH"),
           ("weight_pct", "2 dp"), ("amount_pkr", "2 dp"), ("rationale", "string")], note="1 CASH LINE")
    entity(d, 700, 580, 280, "AuditTrailEntry", [("# sequence", "int > 0"), ("timestamp", "ts aware"),
           ("actor", "6 values"), ("step", "string"), ("explanation", "string"),
           ("source_citation_ids", "list")])
    d.legend(ER_LEGEND)
    return d
