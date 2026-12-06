"""Section 9: domain-specific diagrams (news pipeline, RAG, claim enforcement, isolation)."""

from d_behaviour import ACT_LEGEND
from sdskit import Diagram, decision


def d13a() -> Diagram:
    d = Diagram(
        "news-data-pipeline", 1280, 660,
        "News data pipeline",
        "How news headlines travel from publishers to the Sector Agent: fetch jobs write raw snapshots and "
        "article datasets, FinBERT scores them, the tagging job joins tags and scores, and the agent reads "
        "the tags dataset point in time.",
        "SDS §9.1 · Domain diagram",
        subtitle="Every step left of the Sector Agent is an offline job; the request path only reads "
                 "news/tags/tags-v1/tags.parquet from the HF dataset.",
        caption="Figure 9.1 — News data pipeline. news_rss runs hourly and news_gdelt daily on GitHub Actions; "
                "the Aaj and Nation archive loaders, news_finbert and news_tags are run by hand. The Sector "
                "Agent keeps primary, scored, sector-tagged articles first public in the 30 days before the "
                "as-of day (cut-off 00:00 Pakistan time) and the two newest per sector.",
        status="Status: implemented. FinBERT stays in use: ADR-0005 (drop FinBERT) is withdrawn.",
        evidence=["backend/jobs/news_rss.py", "backend/jobs/news_gdelt.py", "backend/jobs/news_finbert.py",
                  "backend/jobs/news_tags.py", "backend/jobs/config/news_tags.yaml", "backend/app/data/news.py",
                  ".github/workflows/news_rss_hourly.yml", ".github/workflows/news_gdelt_backfill.yml"],
    )
    d.arrow([(200, 328), (280, 328)], "muted", label="items")
    d.arrow([(370, 280), (370, 196)], "muted", label="raw response", side="right")
    d.arrow([(460, 328), (540, 328)], "muted", label="new rows")
    d.arrow([(640, 376), (640, 460)], "muted", label="articles", side="right")
    d.arrow([(740, 508), (820, 508)], "muted", label="scores")
    d.arrow([(740, 328), (820, 328)], "muted", label="articles")
    d.arrow([(910, 460), (910, 376)], "muted", label="join score", side="right")
    d.arrow([(1000, 328), (1080, 328)], "muted", label="tags")
    d.arrow([(1160, 376), (1160, 460)], "accent", label="evidence")
    d.node(40, 280, 160, 96, "News publishers", "RSS feeds · GDELT", sub2="Aaj · Nation", kind="input")
    d.node(280, 280, 180, 96, "Fetch jobs", "news_rss (hourly)", sub2="news_gdelt · archives", tag="JOBS")
    d.node(280, 120, 180, 76, "Raw snapshots", "gzip, never edited", kind="store")
    d.node(540, 280, 200, 96, "Article datasets", "news/rss/articles", sub2="news/backfill/*", tag="HF",
           kind="store")
    d.node(540, 460, 200, 96, "news_finbert", "ProsusAI/finbert", sub2="English rows only", tag="JOB")
    d.node(820, 460, 180, 96, "Sentiment scores", "news/sentiment/…", sub2="scores.parquet", tag="HF",
           kind="store")
    d.node(820, 280, 180, 96, "news_tags", "rules tags-v1", sub2="universe psx_v1", tag="JOB")
    d.node(1080, 280, 160, 96, "Ticker tags", "news/tags/tags-v1", sub2="tags.parquet", tag="HF", kind="store")
    d.node(1080, 460, 160, 96, "Sector Agent", "via data/news.py", sub2="≤ 2 per sector", kind="focal")
    d.legend([("input", "source"), ("backend", "job"), ("store", "dataset"), ("focal", "consumer"),
              ("line-muted", "data flow"), ("line-accent", "request path")])
    return d


def d13b() -> Diagram:
    d = Diagram(
        "rag-point-in-time-retrieval", 1280, 680,
        "RAG index and point-in-time retrieval",
        "SBP monetary policy PDFs are chunked and embedded offline into the macro_sbp collection; at run "
        "time the retriever returns the top three passages published before the cut-off to the Macro "
        "Agent, whose findings are then checked against them.",
        "SDS §9.2 · Domain diagram",
        subtitle="The index is built by hand from the command line; a run only queries it. Passages first "
                 "published on or after 00:00 UTC on the day after the as-of date are never returned.",
        caption="Figure 9.2 — RAG pipeline. The SBP site blocks automated requests, so the PDFs are "
                "downloaded in a browser. rag_build drops and rebuilds the collection, and the store refuses a "
                "query whose embedding provider name or dimension differs from the build. Chunks without a "
                "publication date are indexed but can never be retrieved. Only the macro_sbp namespace exists; "
                "the Sector Agent uses no vector retrieval.",
        status="Status: implemented. Runs use the sentence-transformer provider; the embedding choice "
               "(ADR-0002) is not settled.",
        evidence=["backend/jobs/macro_sbp_documents.py", "backend/app/rag/ingest/sbp_chunks.py",
                  "backend/jobs/rag_build.py", "backend/app/rag/store.py", "backend/app/rag/retrievers.py",
                  "backend/app/rag/embeddings/", "backend/app/orchestration/composition.py",
                  "backend/app/agents/macro.py"],
    )
    d.zone(24, 92, 1072, 324, "Offline · developer CLI", dashed=True)
    d.zone(24, 448, 1072, 152, "Run time · request path")
    d.arrow([(240, 168), (320, 168)], "muted", label="pdf files")
    d.arrow([(520, 168), (600, 168)], "muted", label="chunks")
    d.arrow([(800, 168), (880, 168)], "muted", label="read")
    d.arrow([(980, 216), (980, 348), (520, 348)], "muted", label="vectors", seg=1)
    d.arrow([(420, 396), (420, 480)], "muted", label="nearest", side="right")
    d.arrow([(240, 528), (320, 528)], "muted", label="query")
    d.arrow([(520, 528), (600, 528)], "accent", label="passages")
    d.arrow([(800, 528), (880, 528)], "muted", label="findings")
    d.node(40, 120, 200, 96, "SBP PDFs", "MPS · MPC minutes", sub2="downloaded by hand", kind="input")
    d.node(320, 120, 200, 96, "macro_sbp_documents", "pdfplumber, SHA-256", sub2="sentence chunks", tag="JOB")
    d.node(600, 120, 200, 96, "chunks.parquet", "sbp_documents/", sub2="processed/", kind="store")
    d.node(880, 120, 200, 96, "rag_build", "EmbeddingProvider", sub2="drop + rebuild", tag="JOB")
    d.node(320, 300, 200, 96, "Chroma macro_sbp", "data/rag/chroma", sub2="provider in metadata",
           kind="store")
    d.node(40, 480, 200, 96, "Macro query", "MACRO_QUERY, k = 3", sub2="as_of from the run", kind="input")
    d.node(320, 480, 200, 96, "Retriever", "cut-off · cosine", sub2="top k, tie: record_id", kind="focal")
    d.node(600, 480, 200, 96, "Macro Agent", "passages in prompt", sub2="+ citations")
    d.node(880, 480, 200, 96, "Claim enforcement", "numbers and cues", sub2="vs passages")
    d.legend([("input", "source / input"), ("backend", "job / component"), ("store", "file or index"),
              ("focal", "point-in-time gate"), ("line-muted", "data flow"), ("line-accent", "retrieved")])
    return d


def d13c() -> Diagram:
    d = Diagram(
        "claim-enforcement", 1280, 660,
        "Claim enforcement (grounding)",
        "Each Macro Agent sentence becomes a claim, hard claims are verified lexically against the run's "
        "passages, every claim is recorded, and a hard claim with no match is removed in block mode or "
        "only logged in log_only mode.",
        "SDS §9.3 · Domain diagram",
        subtitle="Numeric and attributed claims can be blocked; qualitative claims are only flagged. Each "
                 "claim is verified once, with no retry and no fallback matcher.",
        caption="Figure 9.3 — Claim enforcement. A hard claim matches only if a cited passage id resolves, "
                "every number appears in a cited passage after normalisation, and every source cue appears "
                "as a whole word. Unresolved passage ids are recorded separately as violations. The mode comes "
                "from ENFORCEMENT_MODE (default block) and is written to the run's enforcement report. Only "
                "the Macro Agent's output is enforced.",
        status="Status: implemented for the Macro Agent only. Sector, Debate and Constructor text is not "
               "claim-checked (see §I).",
        evidence=["backend/app/grounding/claim_extractor.py", "backend/app/grounding/verifier.py",
                  "backend/app/grounding/enforcement.py", "backend/app/grounding/registry.py",
                  "backend/app/grounding/models.py", "backend/app/agents/macro.py"],
    )
    d.arrow([(220, 160), (284, 160)], "muted")
    d.arrow([(316, 160), (400, 160)], "muted", label="hard kind", side="below")
    d.arrow([(300, 176), (300, 280), (740, 280), (740, 208)], "muted", label="qualitative", seg=1)
    d.arrow([(600, 160), (680, 160)], "muted", label="verdict")
    d.arrow([(780, 208), (780, 364)], "muted", label="record", side="right", at=250)
    d.arrow([(796, 380), (984, 380)], "muted", label="yes", side="below")
    d.arrow([(780, 396), (780, 480)], "muted", label="no", side="right")
    d.arrow([(1016, 380), (1080, 380)], "accent", label="block", side="below")
    d.arrow([(1000, 396), (1000, 524), (880, 524)], "muted", label="log_only", seg=1)
    d.node(40, 112, 180, 96, "Extract claims", "one per sentence", sub2="kind of each claim")
    decision(d, 300, 160, "kind?")
    d.node(400, 112, 200, 96, "Verify claim", "cited id resolves", sub2="numbers + cues exact", kind="focal")
    d.node(680, 112, 200, 96, "Claim registry", "one record per claim", sub2="append-only", kind="store")
    decision(d, 780, 380, "hard and unmatched?")
    decision(d, 1000, 380, "mode?")
    d.node(1080, 336, 160, 88, "Sentence removed", "from visible text", sub2="logged WARNING")
    d.node(680, 480, 200, 88, "Sentence kept", "visible text as written", sub2="would-be block logged")
    d.legend([("backend", "step"), ("focal", "matcher"), ("store", "registry"),
              ACT_LEGEND[2],
              ("line-muted", "flow"), ("line-accent", "blocked claim")])
    return d


def d13d() -> Diagram:
    d = Diagram(
        "profile-isolation-boundary", 1280, 720,
        "Profile-isolation boundary",
        "What each agent may see in one run: the questionnaire stays on the investor side, the market agents "
        "and the debate see only the as-of date and market data, and the constructor receives the derived "
        "constraints, the build context and the debate outcome.",
        "SDS §9.4 · Domain diagram",
        subtitle="The market side receives a MarketAgentView whose only field is as_of_date. The questionnaire "
                 "answers never cross the dashed boundary.",
        caption="Figure 9.4 — Profile isolation (CLAUDE.md Rule 1). InvestorSteps are sealed during onboarding "
                "and hold the questionnaire in closures; the pipeline calls them without arguments. The build "
                "context carries the as-of date, the portfolio mode and the investable capital, so the capital "
                "does reach the Portfolio Constructor (discrepancy 16 in §I).",
        status="Status: implemented and covered by backend/tests/isolation/. The Debate Agent receives no "
               "constraints.",
        evidence=["backend/app/orchestration/state.py", "backend/app/orchestration/pipeline.py",
                  "backend/app/orchestration/composition.py", "backend/app/agents/risk_profiler.py",
                  "backend/app/schemas/risk_profiler.py", "backend/app/schemas/portfolio.py",
                  "backend/tests/isolation/"],
    )
    d.zone(24, 92, 352, 476, "Investor side")
    d.zone(408, 92, 512, 476, "Market side · profile-blind", dashed=True)
    d.zone(952, 92, 304, 476, "Construction")
    d.arrow([(140, 216), (140, 280)], "muted", label="answers", side="right")
    d.arrow([(140, 376), (140, 440)], "muted", label="constraints", side="right")
    d.arrow([(320, 216), (320, 440)], "muted", label="as_of, capital", side="right", at=328)
    d.arrow([(560, 216), (560, 280)], "muted", label="as_of_date", side="right")
    d.arrow([(760, 216), (760, 280)], "muted", label="as_of_date", side="right")
    d.arrow([(560, 376), (560, 420), (620, 420), (620, 456)], "muted", label="macro view", seg=0, side="right")
    d.arrow([(760, 376), (760, 420), (700, 420), (700, 456)], "muted", label="sector view", seg=0,
            side="right")
    d.arrow([(760, 504), (976, 504)], "accent", label="debate output", at=880)
    d.arrow([(200, 488), (240, 488), (240, 616), (1160, 616), (1160, 552)], "muted", label="constraints",
            seg=2, side="below", at=640)
    d.arrow([(360, 488), (380, 488), (380, 596), (1040, 596), (1040, 552)], "muted", label="build context",
            seg=2, at=660)
    d.node(48, 120, 304, 96, "Questionnaire", "answers · capital · mode", sub2="investor-only input",
           kind="input")
    d.node(48, 280, 184, 96, "Risk Profiler", "rules risk-rules-v1", sub2="no LLM")
    d.node(48, 440, 152, 96, "Constraints", "risk level · limits", sub2="flags", kind="store")
    d.node(256, 440, 104, 96, "Context", "as_of, mode", sub2="capital", kind="store")
    d.node(480, 120, 360, 96, "MarketAgentView", "as_of_date only", sub2="no profile, no constraints",
           kind="input")
    d.node(480, 280, 160, 96, "Macro Agent", "indicators + SBP", sub2="passages")
    d.node(680, 280, 160, 96, "Sector Agent", "companies + news", sub2="identity only")
    d.node(560, 456, 200, 96, "Debate Agent", "macro + sector views", sub2="no constraints")
    d.node(976, 456, 256, 96, "Portfolio Constructor", "constraints + context", sub2="+ debate output",
           kind="focal")
    d.legend([("input", "input view"), ("backend", "agent"), ("store", "derived object"),
              ("focal", "constructor"), ("line-muted", "data passed"), ("line-accent", "market verdict")])
    return d
