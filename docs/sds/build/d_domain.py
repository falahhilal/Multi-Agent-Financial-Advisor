"""Section 9: domain-specific diagrams (news pipeline, RAG, claim enforcement, isolation)."""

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
    d.width, d.height = 1036, 404
    d.zone(848, 280, 184, 116, "Request path", dashed=True)
    d.arrow([(152, 204), (208, 204)], label="items")
    d.arrow([(286, 168), (286, 104)], label="raw response", side="right")
    d.arrow([(364, 204), (432, 204)], label="new rows")
    d.arrow([(510, 240), (510, 312)], label="articles", side="right")
    d.arrow([(588, 348), (656, 348)], label="scores")
    d.arrow([(588, 204), (656, 204)], label="articles")
    d.arrow([(731, 312), (731, 240)], label="join score", side="right")
    d.arrow([(806, 204), (862, 204)], label="tags")
    d.arrow([(940, 240), (940, 312)], label="evidence", side="right")
    d.node(12, 168, 140, 72, "News publishers", "RSS feeds, GDELT", sub2="Aaj, Nation", kind="input")
    d.node(208, 168, 156, 72, "Fetch jobs", "news_rss (hourly)", sub2="news_gdelt, archives")
    d.node(208, 40, 156, 64, "Raw snapshots", "gzip, never edited", kind="store", shape="database")
    d.node(432, 168, 156, 72, "Article datasets", "HF news/rss/articles", sub2="news/backfill/*", kind="store",
           shape="database")
    d.node(432, 312, 156, 72, "news_finbert", "ProsusAI/finbert", sub2="English rows only")
    d.node(656, 312, 150, 72, "Sentiment scores", "HF news/sentiment/\u2026", sub2="scores.parquet", kind="store",
           shape="database")
    d.node(656, 168, 150, 72, "news_tags", "rules tags-v1", sub2="universe psx_v1")
    d.node(862, 168, 156, 72, "Ticker tags", "HF news/tags/tags-v1", sub2="tags.parquet", kind="store",
           shape="database")
    d.node(862, 312, 156, 72, "Sector Agent", "via data/news.py", sub2="\u2264 2 per sector", kind="focal",
           shape="component")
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
    d.width, d.height = 908, 408
    d.zone(8, 8, 892, 244, "Offline, developer CLI", dashed=True)
    d.zone(8, 276, 892, 120, "Run time, request path")
    d.arrow([(168, 76), (248, 76)], label="pdf files")
    d.arrow([(420, 76), (500, 76)], label="chunks")
    d.arrow([(648, 76), (728, 76)], label="read")
    d.arrow([(806, 112), (806, 196), (420, 196)], label="vectors", seg=1)
    d.arrow([(334, 232), (334, 308)], label="nearest", side="right", at=264)
    d.arrow([(168, 344), (248, 344)], label="query")
    d.arrow([(420, 344), (500, 344)], label="passages")
    d.arrow([(648, 344), (728, 344)], label="findings")
    d.node(24, 40, 144, 72, "SBP PDFs", "MPS, MPC minutes", sub2="downloaded by hand", kind="input")
    d.node(248, 40, 172, 72, "macro_sbp_documents", "pdfplumber, SHA-256", sub2="sentence chunks")
    d.node(500, 40, 148, 72, "chunks.parquet", "sbp_documents/", sub2="processed/", kind="store", shape="database")
    d.node(728, 40, 156, 72, "rag_build", "EmbeddingProvider", sub2="drop + rebuild")
    d.node(248, 160, 172, 72, "Chroma macro_sbp", "data/rag/chroma", sub2="provider in metadata", kind="store",
           shape="database")
    d.node(24, 308, 144, 72, "Macro query", "MACRO_QUERY, k = 3", sub2="as_of from the run", kind="input")
    d.node(248, 308, 172, 72, "Retriever", "cut-off, cosine", sub2="top k, tie: record_id", kind="focal")
    d.node(500, 308, 148, 72, "Macro Agent", "passages in prompt", sub2="+ citations")
    d.node(728, 308, 156, 72, "Claim enforcement", "numbers and cues", sub2="vs passages")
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
    d.width, d.height = 1024, 384
    d.arrow([(156, 76), (196, 76)])
    d.arrow([(228, 76), (320, 76)], label="hard kind", side="below")
    d.arrow([(212, 92), (212, 148), (590, 148), (590, 110)], label="qualitative", seg=1)
    d.arrow([(476, 76), (556, 76)], label="verdict")
    d.arrow([(634, 112), (634, 204)], label="record", side="right", at=150)
    d.arrow([(650, 220), (774, 220)], label="yes", side="below")
    d.arrow([(634, 236), (634, 300)], label="no", side="right")
    d.arrow([(806, 220), (864, 220)], label="block", side="below")
    d.arrow([(790, 236), (790, 336), (722, 336)], label="log_only", seg=0, side="right", at=286)
    d.node(12, 40, 144, 72, "Extract claims", "one per sentence", sub2="kind of each claim", shape="rounded")
    decision(d, 212, 76, "kind?")
    d.node(320, 40, 156, 72, "Verify claim", "cited id resolves", sub2="numbers + cues exact", kind="focal",
           shape="rounded")
    d.node(556, 40, 156, 72, "Claim registry", "one record per claim", sub2="append-only", kind="store",
           shape="database")
    decision(d, 634, 220, "hard and unmatched?")
    decision(d, 790, 220, "mode?")
    d.node(864, 184, 148, 72, "Sentence removed", "from visible text", sub2="logged WARNING", shape="rounded")
    d.node(546, 300, 176, 72, "Sentence kept", "visible text as written", sub2="would-be block logged",
           shape="rounded")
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
    d.width, d.height = 984, 476
    d.zone(8, 8, 288, 392, "Investor side")
    d.zone(320, 8, 312, 392, "Market side, profile-blind", dashed=True)
    d.zone(760, 8, 216, 392, "Construction")
    d.arrow([(92, 112), (92, 176)], label="answers", side="right")
    d.arrow([(92, 248), (92, 312)], label="constraints", side="right")
    d.arrow([(232, 112), (232, 312)], label="as_of, capital", side="on", at=212)
    d.arrow([(400, 112), (400, 176)], label="as_of_date", side="on")
    d.arrow([(552, 112), (552, 176)], label="as_of_date", side="on")
    d.arrow([(400, 248), (400, 312)], label="macro view", side="on")
    d.arrow([(552, 248), (552, 312)], label="sector view", side="on")
    d.arrow([(616, 348), (776, 348)], label="debate output", at=696)
    d.arrow([(92, 384), (92, 444), (904, 444), (904, 384)], label="constraints", seg=1, side="below", at=560)
    d.arrow([(232, 384), (232, 424), (832, 424), (832, 384)], label="build context", seg=1, at=696)
    d.node(24, 40, 240, 72, "Questionnaire", "answers, capital, mode", sub2="investor-only input", kind="input")
    d.node(24, 176, 148, 72, "Risk Profiler", "rules risk-rules-v1", sub2="no LLM")
    d.node(24, 312, 136, 72, "Constraints", "risk level, limits", sub2="flags", kind="store")
    d.node(184, 312, 96, 72, "Context", "as_of, mode", sub2="capital", kind="store")
    d.node(336, 40, 280, 72, "MarketAgentView", "as_of_date only", sub2="no profile, no constraints", kind="input")
    d.node(336, 176, 128, 72, "Macro Agent", "indicators + SBP", sub2="passages")
    d.node(488, 176, 128, 72, "Sector Agent", "companies + news", sub2="identity only")
    d.node(376, 312, 240, 72, "Debate Agent", "macro + sector views", sub2="no constraints")
    d.node(776, 312, 184, 72, "Portfolio Constructor", "constraints + context", sub2="+ debate output",
           kind="focal")
    return d
