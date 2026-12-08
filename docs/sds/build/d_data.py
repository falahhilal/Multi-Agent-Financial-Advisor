"""Section 5.1: logical data model of the actual (file-based) stores."""

from sdskit import Diagram, entity, rel

NO_DB = ("No RDBMS: entities are Parquet/CSV files on the HF dataset, YAML in git, Chroma records and "
         "RunResult JSON. Keys and links are enforced by job code and Pydantic validators, not by a DBMS.")


def _fix(fields):
    """'# → x' (PK and FK) becomes '# x (FK)': the kit prints the combined PK,FK tag at 10px."""
    out = []
    for n, t in fields:
        if n.startswith("#") and "→" in n:
            n = "# " + n.lstrip("#").replace("→", "").strip() + " (FK)"
        out.append((n, t))
    return out


def _w(name, fields, note=None):
    need = 0.62 * 13 * len(name) + 16
    if note:
        need = max(need, 0.58 * 12 * len(note) + 16)
    for n, t in _fix(fields):
        pk = n.startswith("#")
        nm = n.lstrip("#").strip().lstrip("→").strip()
        need = max(need, 34 + 8 + (0.62 if pk else 0.58) * 12 * len(nm) + 0.58 * 12 * len(t) + 20)
    return int(need) + 2


def _e(d, x, y, name, fields, w=None, **kw):
    return entity(d, x, y, w or _w(name, fields, kw.get("note")), name, _fix(fields), **kw)


def _cw(*specs):
    return max(_w(n, f, kw.get("note")) for n, f, kw in specs)


def d04() -> Diagram:
    d = Diagram(
        "erd-overview", 962, 554,
        "Logical data model: overview",
        "Overview of the eight main persisted entities of the advisor — company universe, prices, news "
        "articles and tags, macro observations, SBP chunks, vector records and run results — and how they "
        "link by key.",
        "SDS §5.1 · ER / data model",
        subtitle="The system has no database. This model shows the entities the code actually reads and "
                 "writes, where each one is stored, and the keys that link them.",
        caption="Figure 5.1 — Logical data model overview. PK marks a primary-key column (underlined), "
                "\"(FK)\" marks a key that refers to another entity's key; crow's-foot ends show the "
                "cardinality of each link. N..M links are list-valued columns, not junction tables. "
                "Detail per domain: Figures 5.1a–5.1d.",
        status="Status: implemented as files. " + NO_DB,
        evidence=["backend/universe/psx_v1.yaml", "backend/jobs/company_schemas.py",
                  "backend/jobs/news_common.py", "backend/jobs/news_tags.py", "backend/jobs/macro_*.py",
                  "backend/jobs/macro_sbp_documents.py", "backend/app/rag/store.py", "backend/app/schemas/run.py"],
    )
    NA = ("NewsArticle", [("# article_id", "sha256[:16]"), ("url", "string"),
          ("title", "string"), ("publication time", "ts utc, varies")], dict(note="HF news/rss, news/backfill"))
    NT = ("NewsTag", [("# source_dataset", "string"), ("# → article_id", "string"),
          ("related_tickers", "list → ticker"), ("related_sectors", "list"), ("sentiment_label", "finbert"),
          ("is_primary", "bool")], dict(note="HF news/tags"))
    CO = ("Company", [("# ticker", "string"), ("name", "string"), ("sector", "1 of 6"),
          ("listed_from / to", "date | null")], dict(focal=True, note="git: psx_v1.yaml"))
    DO = ("DailyOHLCV", [("# → ticker", "string"), ("# trade_date", "date"),
          ("open, high, low, close", "decimal"), ("volume", "int")], dict(note="HF company/"))
    MO = ("MacroObservation", [("# series_key", "string"), ("# observation_date", "date"),
          ("value", "float64"), ("published_at", "ts | null")], dict(note="HF macro/"))
    SC = ("SbpChunk", [("# chunk_id", "string"), ("doc_id", "type:date"),
          ("published_at", "ts | null"), ("text", "string")], dict(note="HF macro/sbp"))
    VR = ("VectorRecord", [("# → chunk_id", "string"), ("embedding", "float[384]"),
          ("published_at_ts", "int"), ("namespace", "macro_sbp")], dict(note="local Chroma"))
    RR = ("RunResult", [("# run_id", "uuid hex"), ("as_of_date", "date"),
          ("status", "enum"), ("allocations[].ticker", "→ ticker")], dict(note="JSON, pipeline_runs/"))
    g = 84
    w1 = _cw(NA, MO, SC)
    w2 = _cw(NT, VR)
    w3 = _cw(CO, DO, RR)
    x1, x2 = 24, 24 + w1 + g
    x3 = x2 + w2 + g
    d.width = x3 + w3 + 24
    y_a, y_b, y_c = 24, 214, 404
    mo = _e(d, x1, y_a, *MO[:2], w=w1, **MO[2])
    d.tag_text(x2, y_a + 62, "standalone time series;", layer="top")
    d.tag_text(x2, y_a + 80, "read latest value as of a date", layer="top")
    na = _e(d, x1, y_b, *NA[:2], w=w1, **NA[2])
    nt = _e(d, x2, y_b, *NT[:2], w=w2, **NT[2])
    rr = _e(d, x3, y_a, *RR[:2], w=w3, **RR[2])
    co = _e(d, x3, y_b, *CO[:2], w=w3, **CO[2])
    do = _e(d, x3, y_c, *DO[:2], w=w3, **DO[2])
    sc = _e(d, x1, y_c, *SC[:2], w=w1, **SC[2])
    vr = _e(d, x2, y_c, *VR[:2], w=w2, **VR[2])
    yl = y_b + 70
    cx = x3 + w3 // 2
    rel(d, [(x1 + w1, yl), (x2, yl)], "1", "0..1")
    rel(d, [(x2 + w2, yl), (x3, yl)], "N", "M")
    rel(d, [(cx, co[1] + co[3]), (cx, do[1])], "1", "N")
    rel(d, [(x1 + w1, y_c + 70), (x2, y_c + 70)], "1", "1")
    rel(d, [(cx, rr[1] + rr[3]), (cx, co[1])], "N", "M", label="allocates", side="right")
    d.height = do[1] + do[3] + 24
    return d


def d04a() -> Diagram:
    d = Diagram(
        "erd-company-data", 1000, 606,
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
    UN = ("Universe", [("# version", "psx_v1"), ("companies[]", "18 rows"),
          ("historical_companies[]", "ENGRO"), ("cash", "CASH")], dict(note="git: YAML"))
    SE = ("Sector", [("# name", "1 of 6")], dict(note="literal"))
    CO = ("Company", [("# ticker", "string"), ("name", "string"), ("→ sector", "string"),
          ("board_lot", "int | null"), ("listed_from", "date | null"), ("listed_to", "date | null"),
          ("data_available", "bool")], dict(focal=True))
    DO = ("DailyOHLCV", [("# → ticker", "string"), ("# trade_date", "date"),
          ("open, high, low, close", "decimal > 0"), ("volume", "int ≥ 0"), ("adjusted_close", "null, planned"),
          ("dividend", "decimal | null"), ("source, fetched_at", "provenance")], dict(note="prices/"))
    CA = ("CorporateAction", [("# → ticker", "string"), ("# action_type", "enum(5)"),
          ("# ex_date", "date"), ("announcement_date", "date | null"), ("published_at", "null, planned"),
          ("amount_per_share", "decimal | null")], dict(note="corporate_actions/"))
    CF = ("CompanyFundamental", [("# → ticker", "string"), ("# statement_type", "string"),
          ("# source_item", "string"), ("# period_label", "string"), ("metric, value", "slug, decimal"),
          ("report_date", "date | null")], dict(note="fundamentals/"))
    SM = ("SectorMappingRow", [("# → ticker", "string"), ("universe_version", "psx_v1"),
          ("name", "string"), ("sector", "string"), ("source", "string")], dict(note="reference/ CSV"))
    DM = ("DatasetManifest", [("# id", "stream_dataset"), ("source, fetch_mode", "string"),
          ("fetched_at", "ts utc"), ("git_commit", "sha"), ("files[]", "path, sha256"),
          ("hf_path, hf_revision", "string")], dict(note="1 per dataset"))
    w1 = _cw(UN, SE, DM)
    w2 = _cw(CO, SM)
    w3 = _cw(DO, CA, CF)
    x1 = 24
    x2 = x1 + w1 + 100
    x3 = x2 + w2 + 136
    d.width = x3 + w3 + 24
    dm = _e(d, x1, 24, *DM[:2], w=w1, **DM[2])
    d.tag_text(x1 + w1 + 16, 60, "describes a dataset's files,", layer="top")
    d.tag_text(x1 + w1 + 16, 78, "not individual rows", layer="top")
    un = _e(d, x1, 210, *UN[:2], w=w1, **UN[2])
    se = _e(d, x1, 350, *SE[:2], w=w1, **SE[2])
    co = _e(d, x2, 190, *CO[:2], w=w2, **CO[2])
    do = _e(d, x3, 24, *DO[:2], w=w3, **DO[2])
    ca = _e(d, x3, do[1] + do[3] + 20, *CA[:2], w=w3, **CA[2])
    cf = _e(d, x3, ca[1] + ca[3] + 20, *CF[:2], w=w3, **CF[2])
    sm = _e(d, x2, co[1] + co[3] + 60, *SM[:2], w=w2, **SM[2])
    cr = x2 + w2
    # each relationship gets its own route: prices leave the top edge, actions go straight across,
    # statements bend down in their own column
    xp = cr - 40
    xs = cr + 40
    rel(d, [(un[0] + w1, 250), (x2, 250)], "1", "1..*", label="lists")
    rel(d, [(se[0] + w1, 366), (x2, 366)], "1", "1..*", label="groups")
    rel(d, [(xp, co[1]), (xp, 100), (x3, 100)], "1", "0..*", label="prices", label_seg=1)
    rel(d, [(cr, 300), (x3, 300)], "1", "0..*", label="actions")
    rel(d, [(cr, 345), (xs, 345), (xs, cf[1] + 60), (x3, cf[1] + 60)], "1", "0..*", label="statements",
        label_seg=1, side="right", label_at=cf[1] + 20)
    cx = x2 + w2 // 2
    rel(d, [(cx, co[1] + co[3]), (cx, sm[1])], "1", "1", label="mapped as", side="right")
    d.height = max(sm[1] + sm[3], cf[1] + cf[3]) + 24
    return d


def d04b() -> Diagram:
    d = Diagram(
        "erd-macro-sbp-data", 1000, 554,
        "Data model: macro series and SBP documents",
        "Entities of the macro stream — SBP EasyData, US and World Bank series, Brent, and the SBP monetary "
        "policy documents split into chunks, decisions and vector records.",
        "SDS §5.1b · ER / data model",
        subtitle="Mahrukh's macro stream (HF macro/<dataset>/). Each series dataset is one Parquet file "
                 "keyed by series and date; SBP PDFs become chunks that feed the retrieval index.",
        caption="Figure 5.1b — Macro and SBP data. Dashed box = derived, no own file: SbpDocument is not "
                "stored as its own file; doc_id (\"doc_type:event_date\") is derived and repeated in chunks "
                "and decisions. Chunks whose published_at is null (MPC minutes) are indexed but never "
                "retrievable.",
        status="Status: implemented as files. " + NO_DB,
        evidence=["backend/jobs/easydata.py", "backend/jobs/macro_policy_rate.py", "backend/jobs/macro_fx.py",
                  "backend/jobs/macro_us_effr.py", "backend/jobs/macro_worldbank_wdi.py",
                  "backend/jobs/macro_brent.py", "backend/jobs/macro_sbp_documents.py",
                  "backend/app/rag/ingest/sbp_chunks.py", "backend/app/rag/store.py",
                  "backend/app/data/macro_indicators.py"],
    )
    MO = ("MacroObservation", [("# series_key", "string"), ("# observation_date", "date"),
          ("value", "float64"), ("unit", "string"), ("published_at", "ts | null"),
          ("published_at_basis", "string"), ("dataset_name", "string")], dict(note="6 EasyData sets"))
    UM = ("UsMacroObservation", [("# series_key", "string"),
          ("# observation_date", "date"), ("value", "float64"), ("unit", "string"),
          ("published_at", "ts")], dict(note="EFFR, UST, H.10"))
    WD = ("WdiObservation", [("# series_key", "string"), ("# observation_year", "int32"),
          ("value", "float64"), ("published_at_rule", "string")], dict(note="World Bank"))
    BR = ("BrentObservation", [("# period", "yyyyMmm"), ("observation_month", "date"),
          ("value", "float64"), ("source_sha256", "string")], dict(note="Pink Sheet"))
    SD = ("SbpDocument", [("# doc_id", "type:date"), ("doc_type", "string"),
          ("event_date", "date"), ("source_file", "pdf name")], dict(note="derived", dashed=True))
    DE = ("SbpDecision", [("# → doc_id", "string"), ("decision", "string"),
          ("rate_after", "float64"), ("change_bps", "int"), ("parse_status", "string")], dict(note="decisions"))
    SC = ("SbpChunk", [("# chunk_id", "sha-pNNN-cNNN"), ("→ doc_id", "string"),
          ("file_sha256", "string"), ("pdf_page", "int"), ("section_heading", "string | null"),
          ("published_at", "ts | null"), ("text", "string")], dict(focal=True, note="chunks"))
    VR = ("VectorRecord", [("# → chunk_id", "string"), ("embedding", "float[384]"),
          ("source_name", "SBP type date"), ("published_at_ts", "int (-1 = null)"),
          ("namespace", "macro_sbp")], dict(note="local Chroma"))
    w1 = _cw(MO, UM, WD)
    w2 = _cw(DE, VR, BR)
    w3 = _cw(SD, SC)
    x1 = 24
    x2 = x1 + w1 + 130
    x3 = x2 + w2 + 60
    d.width = x3 + w3 + 24
    mo = _e(d, x1, 24, *MO[:2], w=w1, **MO[2])
    um = _e(d, x1, mo[1] + mo[3] + 24, *UM[:2], w=w1, **UM[2])
    wd = _e(d, x1, um[1] + um[3] + 24, *WD[:2], w=w1, **WD[2])
    de = _e(d, x2, 24, *DE[:2], w=w2, **DE[2])
    sd = _e(d, x3, 24, *SD[:2], w=w3, **SD[2])
    sc = _e(d, x3, sd[1] + sd[3] + 60, *SC[:2], w=w3, **SC[2])
    vr = _e(d, x2, sc[1], *VR[:2], w=w2, **VR[2])
    br = _e(d, x2, wd[1], *BR[:2], w=w2, **BR[2])
    d.tag_text(x3, wd[1] + 30, "series are independent; the pipeline", layer="top")
    d.tag_text(x3, wd[1] + 48, "reads 12 required series_keys", layer="top")
    rel(d, [(x1 + w1, 70), (x2, 70)], "0..1", "0..1", label="cross-check", dashed=True)
    rel(d, [(x3, 70), (x2 + w2, 70)], "1", "0..1")
    cx = x3 + w3 // 2
    rel(d, [(cx, sd[1] + sd[3]), (cx, sc[1])], "1", "1..*", label="split into", side="right")
    rel(d, [(x3, sc[1] + 50), (x2 + w2, sc[1] + 50)], "1", "1")
    d.height = max(wd[1] + wd[3], br[1] + br[3], sc[1] + sc[3]) + 24
    return d


def d04c() -> Diagram:
    d = Diagram(
        "erd-news-data", 1000, 604,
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
    GA = ("GdeltArticle", [("# article_id", "string"), ("url", "string"),
          ("seendate", "ts utc"), ("query_sha", "string")], dict(note="gdelt/"))
    GF = ("GdeltFullText", [("# → article_id", "string"), ("title", "string"),
          ("first_public_at", "ts utc"), ("full_text", "string")], dict(note="gdelt_text/"))
    RA = ("RssArticle", [("# article_id", "string"), ("canonical_url", "string"),
          ("published_at", "ts utc"), ("feed_name", "string")], dict(note="rss/, hourly"))
    AA = ("AajArticle", [("# article_id", "string"), ("site_article_id", "string"),
          ("published_at", "ts utc"), ("tags", "list")], dict(note="aaj_psx/"))
    NA = ("NationArticle", [("# article_id", "string"), ("url_day", "date"),
          ("first_public_at", "ts utc"), ("is_market", "bool")], dict(note="nation/"))
    FS_ = ("FinbertScore", [("# source_dataset", "string"), ("# → article_id", "string"),
           ("label", "pos | neg | neutral"), ("score_positive..neutral", "float32"),
           ("model_revision", "0bc2ac10")], dict(note="sentiment/"))
    NT = ("NewsTag", [("# source_dataset", "string"), ("# → article_id", "string"),
          ("related_tickers", "list → ticker"), ("related_sectors", "list"), ("sentiment_label", "string"),
          ("is_primary", "bool"), ("market_relevant", "bool")], dict(focal=True, note="tags/tags-v1"))
    CO = ("Company", [("# ticker", "string"), ("sector", "1 of 6")], dict(note="git: universe"))
    ws = max(_cw(GA, GF, RA, AA, NA), 210)
    zx, zy = 24, 24
    ya, yb = zy + 28, zy + 28 + 126 + 18
    xa = zx + 20
    xf = xa + ws + 64
    xr = xf + ws + 24
    ga = _e(d, xa, ya, *GA[:2], w=ws, **GA[2])
    gf = _e(d, xf, ya, *GF[:2], w=ws, **GF[2])
    ra = _e(d, xr, ya, *RA[:2], w=ws, **RA[2])
    aa = _e(d, xa, yb, *AA[:2], w=ws, **AA[2])
    na = _e(d, xa + ws + 24, yb, *NA[:2], w=ws, **NA[2])
    zw = xr + ws + 20 - zx
    zh = yb + na[3] + 12 - zy
    d.zone(zx, zy, zw, zh, "Source article datasets · keyed by article_id")
    rel(d, [(xa + ws, ya + 70), (xf, ya + 70)], "1", "0..1")
    yc = zy + zh + 60
    wf = _w(*FS_[:2], FS_[2]["note"])
    wn = _w(*NT[:2], NT[2]["note"])
    fs = _e(d, zx, yc, *FS_[:2], w=wf, **FS_[2])
    xn = zx + wf + 60
    nt = _e(d, xn, yc, *NT[:2], w=wn, **NT[2])
    xc = xn + wn + 130
    co = _e(d, xc, yc, *CO[:2], **CO[2])
    sx = zx + wf // 2
    tx = xn + wn // 2
    rel(d, [(sx, zy + zh), (sx, yc)], "1", "0..*", label="scored", side="right")
    rel(d, [(tx, zy + zh), (tx, yc)], "1", "0..*", label="tagged", side="right")
    rel(d, [(zx + wf, yc + 70), (xn, yc + 70)], "1", "1")
    rel(d, [(xn + wn, yc + 50), (xc, yc + 50)], "N", "M", label="mentions")
    d.width = max(xc + co[2], zx + zw) + 24
    d.height = nt[1] + nt[3] + 24
    return d


def d04d() -> Diagram:
    d = Diagram(
        "erd-run-record", 1000, 580,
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
    RR = ("RunResult", [("schema_version", "1.0"), ("status", "succeeded | failed"),
          ("as_of_date", "date"), ("failed_step", "step | null"), ("error", "string | null"),
          ("risk_profile", "0..1"), ("macro, sector", "0..1 each"), ("debate", "0..1"),
          ("portfolio", "0..1")], dict(focal=True, note="JSON"))
    MD = ("RunMetadata", [("# run_id", "uuid hex"), ("started_at", "ts"),
          ("finished_at", "ts"), ("git_sha", "string | null"), ("universe_version", "psx_v1"),
          ("component_versions", "map")], {})
    ST = ("StepRecord", [("step", "5 names"), ("status", "succeeded|failed|skipped"),
          ("started_at", "ts | null"), ("finished_at", "ts | null"), ("error", "string | null")],
          dict(note="exactly 5"))
    RK = ("RiskConstraints", [("risk_level", "3 levels"), ("max_equity_pct", "0..100"),
          ("min_liquidity_pct", "0..100"), ("max_single_stock_pct", "0..100"),
          ("max_sector_pct", "0..100"), ("time_horizon", "enum"), ("behavioral_flags", "list")], {})
    DB = ("DebateOutput", [("winning_agent", "4 values"), ("arguments[]", "1..*"),
          ("market_view", "6 sectors + overall"), ("unresolved[]", "0..*"), ("unresolved_sectors", "list"),
          ("confidence_score", "0..1")], {})
    PF = ("PortfolioOutput", [("portfolio_mode", "new | rebalance"),
          ("total_portfolio_value", "pkr"), ("tie_breaker_triggered", "bool"), ("winning_agent", "string"),
          ("metrics", "null, planned"), ("debate_summary", "string")], {})
    AL = ("AllocationLine", [("ticker", "→ universe"), ("sector", "null for CASH"),
          ("weight_pct", "2 dp"), ("amount_pkr", "2 dp"), ("rationale", "string")], dict(note="1 CASH line"))
    AU = ("AuditTrailEntry", [("# sequence", "int > 0"), ("timestamp", "ts aware"),
          ("actor", "6 values"), ("step", "string"), ("explanation", "string"),
          ("source_citation_ids", "list")], {})
    w1 = _cw(MD, ST, AL)
    w2 = _cw(RR, PF)
    w3 = _cw(RK, DB, AU)
    x1 = 24
    x2 = x1 + w1 + 118
    x3 = x2 + w2 + 128
    d.width = x3 + w3 + 24
    md = _e(d, x1, 24, *MD[:2], w=w1, **MD[2])
    rr = _e(d, x2, 24, *RR[:2], w=w2, **RR[2])
    rk = _e(d, x3, 24, *RK[:2], w=w3, **RK[2])
    st = _e(d, x1, md[1] + md[3] + 30, *ST[:2], w=w1, **ST[2])
    db = _e(d, x3, rk[1] + rk[3] + 30, *DB[:2], w=w3, **DB[2])
    pf = _e(d, x2, rr[1] + rr[3] + 50, *PF[:2], w=w2, **PF[2])
    al = _e(d, x1, st[1] + st[3] + 40, *AL[:2], w=w1, **AL[2])
    au = _e(d, x3, db[1] + db[3] + 30, *AU[:2], w=w3, **AU[2])
    rel(d, [(x2, 70), (x1 + w1, 70)], "1", "1", label="metadata")
    rel(d, [(x2, st[1] + 26), (x1 + w1, st[1] + 26)], "1", "5", label="steps")
    rel(d, [(x2 + w2, 70), (x3, 70)], "1", "0..1", label="risk_profile")
    rel(d, [(x2 + w2, db[1] + 14), (x3, db[1] + 14)], "1", "0..1", label="debate")
    cx = x2 + w2 // 2
    rel(d, [(cx, rr[1] + rr[3]), (cx, pf[1])], "1", "0..1", label="portfolio", side="right")
    rel(d, [(x2, pf[1] + 120), (x1 + w1, pf[1] + 120)], "1", "1..*", label="allocations")
    rel(d, [(x2 + w2, pf[1] + 130), (x3, pf[1] + 130)], "1", "1..*", label="audit_trail")
    d.height = max(al[1] + al[3], au[1] + au[3]) + 24
    return d
