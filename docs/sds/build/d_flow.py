"""Section 4: data flow diagrams (Gane-Sarson style)."""

from sdskit import Diagram, dfd_process, dfd_store



def ext(d: Diagram, x, y, w, h, eid, name, sub=None, sub2=None, kind="input"):
    """External entity: square box with its id (E1..E5) in the top-left corner."""
    d.node(x, y, w, h, name, sub, sub2=sub2, kind=kind, shape="external")
    d.tag_text(x + 7, y + 16, eid, weight="bold", layer="top")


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
                "either from the web frontend's questionnaire (branch feature/frontend-integration) "
                "or directly. Scheduled news jobs are "
                "triggered by GitHub Actions; every other job, the index build and saved runs are started "
                "by a developer from the command line.",
        status="Status: implemented flows only. No user accounts, payments, broker or order flows exist "
               "(CLAUDE.md Rule 8).",
        evidence=["backend/app/api/routes.py", "backend/app/orchestration/composition.py", "backend/jobs/",
                  "backend/scripts/run_pipeline_demo.py", ".github/workflows/", "backend/app/agents/"],
    )
    d.width, d.height = 1000, 476
    d.arrow([(186, 64), (510, 64), (510, 190)], label="source data", seg=0)
    d.arrow([(186, 228), (390, 228)], label="questionnaire")
    d.arrow([(390, 260), (186, 260)], label="run result", side="below")
    d.arrow([(186, 400), (470, 400), (470, 340)], label="job commands", seg=0)
    d.arrow([(550, 340), (550, 436), (186, 436)], label="saved runs", seg=1, side="below")
    d.arrow([(630, 200), (800, 200)], label="prompts")
    d.arrow([(800, 232), (630, 232)], label="json output", side="below")
    d.arrow([(630, 300), (800, 300)], label="datasets")
    d.arrow([(800, 332), (630, 332)], label="datasets, tags", side="below")
    dfd_process(d, 390, 190, 240, 150, "0", "PSX Advisor System",
                ["recommendation pipeline", "+ ingestion jobs"], focal=True)
    ext(d, 16, 24, 170, 80, "E2", "Data Publishers", "PSX, SBP, World Bank", "US Fed, news feeds")
    ext(d, 16, 192, 170, 96, "E1", "Retail Investor", "questionnaire,", "as-of date")
    ext(d, 16, 380, 170, 72, "E3", "Research Developer", "CLI, local machine")
    ext(d, 800, 168, 184, 80, "E4", "Groq LLM API", "OpenAI-compatible", kind="external")
    ext(d, 800, 284, 184, 80, "E5", "HF Dataset Hub", "fyp-psx-advisor/fyp-data", kind="external")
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
    d.width, d.height = 1000, 492
    d.arrow([(148, 210), (240, 210)], label="source data")
    d.arrow([(330, 150), (330, 68), (512, 68)], label="datasets", seg=1)
    d.arrow([(512, 84), (390, 84), (390, 150)], label="existing files", seg=0, side="below")
    d.arrow([(330, 270), (330, 356), (512, 356)], label="macro + sbp", seg=1)
    d.arrow([(712, 68), (808, 68)], label="articles")
    d.arrow([(808, 84), (712, 84)], label="scores, tags", side="below")
    d.arrow([(712, 356), (808, 356)], label="sbp chunks")
    d.arrow([(898, 404), (898, 452)], label="vectors", side="right")
    ext(d, 8, 166, 140, 88, "E2", "Data Publishers", "PSX, SBP, WB", "US Fed, news", kind="input")
    dfd_process(d, 240, 150, 200, 120, "1", "Collect & publish", ["Ingestion Jobs", "jobs/*"], focal=True)
    dfd_process(d, 808, 24, 180, 104, "2", "Enrich news", ["FinBERT score, tag"])
    dfd_process(d, 808, 300, 180, 104, "3", "Build vector index", ["Index Builder"])
    dfd_store(d, 512, 60, 200, "D1", "HF Dataset Hub")
    dfd_store(d, 512, 340, 200, "D2", "Local Data Store")
    dfd_store(d, 808, 452, 180, "D3", "Vector Index")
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
    d.width, d.height = 992, 556
    d.arrow([(320, 80), (320, 150)], label="indicators", side="right")
    d.arrow([(440, 80), (440, 150)], label="passages", side="right")
    d.arrow([(365, 490), (365, 426)], label="news tags", side="right")
    d.arrow([(460, 198), (625, 198), (625, 240)], label="macro view", seg=0)
    d.arrow([(460, 378), (625, 378), (625, 344)], label="sector view", seg=0, side="below")
    d.arrow([(710, 292), (810, 292)], label="debate output")
    d.arrow([(83, 252), (83, 340)], label="questionnaire", side="right")
    d.arrow([(83, 436), (83, 540), (895, 540), (895, 344)], label="constraints", seg=1, at=700)
    d.arrow([(895, 240), (895, 28), (83, 28), (83, 180)], label="run result", seg=1)
    ext(d, 8, 180, 150, 72, "E1", "Retail Investor", "via POST /runs", kind="input")
    dfd_process(d, 8, 340, 170, 96, "4", "Profile investor", ["Risk Profiler, rules"])
    dfd_process(d, 270, 150, 190, 96, "5", "Analyse macro", ["Macro Agent, LLM"])
    dfd_process(d, 270, 330, 190, 96, "6", "Analyse sectors", ["Sector Agent, LLM"])
    dfd_process(d, 540, 240, 170, 104, "7", "Debate views", ["Debate Agent, LLM"], focal=True)
    dfd_process(d, 810, 240, 170, 104, "8", "Construct portfolio", ["quant + LLM prose"])
    dfd_store(d, 200, 48, 180, "D2", "Local Data Store")
    dfd_store(d, 410, 48, 170, "D3", "Vector Index")
    dfd_store(d, 265, 490, 200, "D1", "HF Dataset Hub")
    return d
