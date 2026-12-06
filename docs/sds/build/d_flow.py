"""Section 4: data flow diagrams (Gane-Sarson style)."""

from sdskit import Diagram, dfd_process, dfd_store

DFD_LEGEND = [("input", "external entity"), ("backend", "process"), ("store", "data store"),
              ("line-muted", "data flow")]


def d06() -> Diagram:
    d = Diagram(
        "dfd-level-0", 1280, 600,
        "Data flow diagram, level 0 (context)",
        "The whole system as one process, with the five external entities it exchanges data with: the "
        "retail investor, the data publishers, the research developer, the Groq LLM API and the Hugging "
        "Face dataset hub.",
        "SDS §4.1 · DFD level 0",
        subtitle="One process for the whole system. The Groq API and the Hugging Face hub are outside the "
                 "repository, so they are drawn as external entities here.",
        caption="Figure 4.1 — Context diagram. The investor reaches the system through POST /api/v1/runs, "
                "either from the web frontend's questionnaire (branch feature/frontend-integration, not yet "
                "merged) or directly. Scheduled news jobs are "
                "triggered by GitHub Actions; every other job, the index build and saved runs are started "
                "by a developer from the command line.",
        status="Status: implemented flows only. No user accounts, payments, broker or order flows exist "
               "(CLAUDE.md Rule 8).",
        evidence=["backend/app/api/routes.py", "backend/app/orchestration/composition.py", "backend/jobs/",
                  "backend/scripts/run_pipeline_demo.py", ".github/workflows/", "backend/app/agents/"],
    )
    d.arrow([(220, 288), (500, 288)], "muted", label="questionnaire")
    d.arrow([(500, 332), (220, 332)], "accent", label="run result", side="below")
    d.arrow([(220, 124), (600, 124), (600, 232)], "muted", label="source data", seg=0)
    d.arrow([(220, 472), (560, 472), (560, 380)], "muted", label="job commands", seg=0)
    d.arrow([(640, 380), (640, 504), (220, 504)], "muted", label="saved runs", seg=1, side="below")
    d.arrow([(780, 264), (1040, 264)], "link", label="prompts")
    d.arrow([(1040, 304), (780, 304)], "link", label="json output", side="below")
    d.arrow([(740, 380), (740, 444), (1040, 444)], "link", label="datasets", seg=1)
    d.arrow([(1040, 484), (700, 484), (700, 380)], "link", label="datasets, tags", seg=0, side="below")
    dfd_process(d, 500, 232, 280, 148, "0", "PSX Advisor System",
                ["recommendation pipeline", "+ ingestion jobs"], focal=True)
    d.node(40, 256, 180, 100, "Retail Investor", "questionnaire, as-of date", kind="input", tag="E1")
    d.node(40, 80, 180, 88, "Data Publishers", "PSX · SBP · World Bank", sub2="US Fed · news feeds",
           kind="input", tag="E2")
    d.node(40, 440, 180, 88, "Research Developer", "CLI, local machine", kind="input", tag="E3")
    d.node(1040, 240, 200, 88, "Groq LLM API", "OpenAI-compatible", kind="external", tag="E4")
    d.node(1040, 420, 200, 88, "HF Dataset Hub", "fyp-psx-advisor/fyp-data", kind="external", tag="E5")
    d.legend([("input", "external entity"), ("external", "external service"), ("focal", "process"),
              ("line-muted", "data flow"), ("line-link", "crosses network")])
    return d


def d07a() -> Diagram:
    d = Diagram(
        "dfd-level-1-data-preparation", 1280, 640,
        "Data flow diagram, level 1: data preparation (offline)",
        "Offline half of the system: ingestion jobs collect source data and publish datasets, the news "
        "enrichment jobs add sentiment and tags, and the index builder turns SBP chunks into vectors.",
        "SDS §4.2a · DFD level 1",
        subtitle="These processes run before any recommendation, never in the request path. Processes 4–8 "
                 "(the recommendation run) are in Figure 4.2b.",
        caption="Figure 4.2a — Level-1 DFD, data preparation. Process 1 groups the company, macro and news "
                "loaders in backend/jobs/; the RSS and GDELT news jobs run on GitHub Actions, the rest by "
                "hand. Local copies of HF datasets are fetched manually; a store-to-store copy is not a "
                "process in the code, so it is not drawn.",
        status="Status: implemented. Collected data is never committed to git; manifests are "
               "(backend/data_manifests/).",
        evidence=["backend/jobs/common.py", "backend/jobs/news_rss.py", "backend/jobs/news_finbert.py",
                  "backend/jobs/news_tags.py", "backend/jobs/macro_sbp_documents.py", "backend/jobs/rag_build.py",
                  "backend/app/rag/ingest/sbp_chunks.py", ".github/workflows/news_rss_hourly.yml"],
    )
    d.arrow([(200, 276), (300, 276)], "muted", label="source data")
    d.arrow([(420, 216), (420, 140), (640, 140)], "muted", label="datasets", seg=1)
    d.arrow([(640, 156), (480, 156), (480, 216)], "muted", label="existing files", seg=0, side="below")
    d.arrow([(420, 336), (420, 418), (640, 418)], "muted", label="macro + sbp", seg=1)
    d.arrow([(920, 140), (1040, 140)], "muted", label="articles")
    d.arrow([(1040, 160), (920, 160)], "muted", label="scores, tags", side="below")
    d.arrow([(920, 418), (1040, 418)], "muted", label="sbp chunks")
    d.arrow([(1140, 472), (1140, 520)], "muted", label="vectors", side="right")
    d.node(40, 232, 160, 88, "Data Publishers", "PSX · SBP · WB", sub2="US Fed · news", kind="input",
           tag="E2")
    dfd_process(d, 300, 216, 240, 120, "1", "Collect & publish", ["Ingestion Jobs", "jobs/*"], focal=True)
    dfd_process(d, 1040, 96, 200, 104, "2", "Enrich news", ["FinBERT score, tag"])
    dfd_process(d, 1040, 368, 200, 104, "3", "Build vector index", ["Index Builder"])
    dfd_store(d, 640, 128, 280, "D1", "HF Dataset Hub")
    dfd_store(d, 640, 400, 280, "D2", "Local Data Store")
    dfd_store(d, 1040, 520, 200, "D3", "Vector Index")
    d.legend(DFD_LEGEND)
    return d


def d07b() -> Diagram:
    d = Diagram(
        "dfd-level-1-recommendation-run", 1280, 760,
        "Data flow diagram, level 1: recommendation run (online)",
        "Online half of the system: one run profiles the investor, analyses macro and sector evidence, "
        "debates the two views and constructs the portfolio returned to the investor.",
        "SDS §4.2b · DFD level 1",
        subtitle="The investor's answers reach only process 4. Processes 5–7 see the as-of date and market "
                 "data only; process 8 sees the derived constraints and the capital, never the answers.",
        caption="Figure 4.2b — Level-1 DFD, recommendation run. Processes 5–8 also exchange prompts and "
                "structured JSON with the Groq LLM API (E4 in Figure 4.1), omitted for clarity. Processes 6 "
                "and 8 also read the universe file (git). The investable capital in the request reaches process 8 "
                "directly as build context (not drawn). A CLI run can save the run result as JSON (--out); "
                "the API does not persist it.",
        status="Status: implemented for portfolio_mode \"new\". Rebalance is rejected by the API (501).",
        evidence=["backend/app/orchestration/pipeline.py", "backend/app/orchestration/composition.py",
                  "backend/app/orchestration/state.py", "backend/app/agents/", "backend/app/data/news.py",
                  "backend/app/data/macro_indicators.py", "backend/app/rag/retrievers.py"],
    )
    d.arrow([(420, 132), (420, 216)], "muted", label="indicators", side="right")
    d.arrow([(580, 132), (580, 216)], "muted", label="passages", side="right")
    d.arrow([(500, 560), (500, 488)], "muted", label="news tags", side="right")
    d.arrow([(620, 264), (700, 264), (700, 320), (760, 320)], "muted", label="macro view", seg=0)
    d.arrow([(620, 436), (700, 436), (700, 384), (760, 384)], "muted", label="sector view", seg=0,
            side="below")
    d.arrow([(940, 352), (1040, 352)], "muted", label="debate output")
    d.arrow([(120, 408), (120, 520)], "muted", label="questionnaire", side="right")
    d.arrow([(140, 624), (140, 664), (1140, 664), (1140, 408)], "muted", label="constraints", seg=1)
    d.arrow([(1140, 296), (1140, 64), (120, 64), (120, 296)], "accent", label="run result", seg=1)
    d.node(40, 296, 160, 112, "Retail Investor", "via POST /runs", kind="input", tag="E1")
    dfd_process(d, 40, 520, 200, 104, "4", "Profile investor", ["Risk Profiler · rules"])
    dfd_process(d, 400, 216, 220, 104, "5", "Analyse macro", ["Macro Agent · LLM"])
    dfd_process(d, 400, 384, 220, 104, "6", "Analyse sectors", ["Sector Agent · LLM"])
    dfd_process(d, 760, 296, 180, 112, "7", "Debate views", ["Debate Agent · LLM"], focal=True)
    dfd_process(d, 1040, 296, 200, 112, "8", "Construct portfolio", ["quant + LLM prose"])
    dfd_store(d, 240, 96, 240, "D2", "Local Data Store")
    dfd_store(d, 560, 96, 240, "D3", "Vector Index")
    dfd_store(d, 400, 560, 280, "D1", "HF Dataset Hub")
    d.legend(DFD_LEGEND)
    return d
