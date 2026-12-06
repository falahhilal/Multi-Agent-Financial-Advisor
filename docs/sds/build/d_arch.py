"""Section 3: system-level architecture, software architecture, deployment."""

from sdskit import (ACCENT, INK, MONO, MUTED, PAPER, SANS, SOFT, WHITE, Diagram,
                    acc, esc, ink, r4, text_w)

from d_ui import FE_BRANCH

STATUS_FE = ("Status: implemented. The Web Frontend calls the API for new-portfolio runs only on "
             + FE_BRANCH + "; its other workspace pages show the returned run.")


def d01() -> Diagram:
    d = Diagram(
        "system-level-architecture", 1280, 700,
        "System-level architecture",
        "Component view of the PSX advisor: investor-facing web frontend and API, the recommendation pipeline, "
        "offline ingestion jobs, local stores and the three external services they use.",
        "SDS §3.1 · Architecture diagram",
        subtitle="Major components inside the repository, the actors and external systems around them, "
                 "and who calls whom.",
        caption="Figure 3.1 — System-level architecture. Arrows point from the component that initiates "
                "the interaction. The Research Developer runs the ingestion jobs and the CLI demo by hand; "
                "two news jobs also run on a GitHub Actions schedule. The frontend posts the questionnaire to "
                "POST /api/v1/runs; investors can also call the API directly.",
        status=STATUS_FE,
        evidence=["backend/app/main.py", "backend/app/api/routes.py", "backend/app/orchestration/composition.py",
                  "backend/app/orchestration/pipeline.py", "backend/jobs/common.py", "backend/app/data/news.py",
                  "backend/app/rag/store.py", "frontend/src/lib/api.ts", "frontend/src/app/app/create/page.tsx",
                  ".github/workflows/news_rss_hourly.yml"],
    )
    d.width, d.height = 1048, 452
    d.zone(184, 52, 600, 340, "This repository")
    d.zone(836, 72, 200, 320, "External services", dashed=True)

    d.arrow([(84, 88), (84, 32), (482, 32), (482, 96)], label="JSON over HTTP", seg=1, at=300)
    d.arrow([(100, 112), (200, 112)], label="browses")
    d.arrow([(360, 128), (412, 128)], label="HTTP")
    d.arrow([(552, 128), (604, 128)], label="run")
    d.arrow([(764, 128), (852, 128)], label="prompts")
    d.arrow([(684, 168), (684, 296)], label="reads", side="right")
    d.arrow([(744, 168), (744, 232), (912, 232), (912, 296)], label="news tags", seg=1)
    d.arrow([(360, 332), (604, 332)], label="writes")
    d.arrow([(280, 364), (280, 424), (960, 424), (960, 364)], label="upload", seg=1)
    d.arrow([(852, 348), (764, 348)], dashed=True, label="manual copy", side="below")
    d.arrow([(152, 332), (200, 332)], label="https")

    d.actor(84, 92, "Retail Investor", "or API client")
    d.node(12, 300, 140, 64, "Data Publishers", "SBP, PSX, news", kind="external")
    d.node(200, 96, 160, 64, "Web Frontend", "Next.js 15", shape="component")
    d.node(412, 96, 140, 64, "Advisor API", "FastAPI", shape="component")
    d.node(604, 96, 160, 72, "Recommendation\nPipeline", "5 agents", kind="focal", shape="component")
    d.node(200, 300, 160, 64, "Ingestion Jobs", "backend/jobs", shape="component")
    d.node(604, 296, 160, 72, "Local Data Store", "data/, Chroma", kind="store", shape="database")
    d.node(852, 96, 170, 64, "Groq LLM API", "gpt-oss-120b", kind="external", shape="component")
    d.node(852, 300, 170, 64, "HF Dataset Hub", "private dataset", kind="external", shape="component")
    return d


# --------------------------------------------------------------------- 02
LAYERS = [
    ("L1", "Presentation", "Web Frontend", ["/ landing", "/app workspace", "lib/api.ts", "api.generated.ts"],
     "Next.js · calls L2", False),
    ("L2", "API", "Advisor API", ["GET /health", "POST /runs", "CORS", "api/schemas.py"],
     "FastAPI · /api/v1", False),
    ("L3", "Orchestration", "Pipeline Orchestrator", ["composition.py", "pipeline.py", "investor.py", "state.py"],
     "plain Python", False),
    ("L4", "Agents", "five pipeline steps", ["Risk Profiler", "Macro Agent", "Sector Agent", "Debate Agent",
                                             "Portfolio Constructor"], "4 of 5 call Groq", True),
    ("L5", "Domain services", "deterministic services", ["Quant Engine", "Claim Checker", "Retrieval Service"],
     "no LLM in quant", False),
    ("L6", "Data access", "Data Readers", ["macro_indicators.py", "news.py", "rag/store.py", "universe.py"],
     "Parquet · Chroma · YAML", False),
]


def d02() -> Diagram:
    d = Diagram(
        "software-architecture", 1280, 640,
        "Software architecture (logical layers)",
        "Six logical layers of the advisor software, from the Next.js presentation layer through the FastAPI "
        "transport, orchestration, agents and deterministic services down to data access, with Pydantic "
        "contracts shared across layers.",
        "SDS §3.2 · Layer stack",
        subtitle="How the code under frontend/src and backend/app is organised. Each layer calls only the "
                 "layers below it; contracts in app/schemas are shared by L2–L6.",
        caption="Figure 3.2 — Software architecture. Module names are the actual files or packages. "
                "Offline ingestion (backend/jobs) and the index build sit outside this request path; "
                "see Figures 13.1 and 13.2.",
        status=("Status: implemented. L1 calls L2 from the create page on " + FE_BRANCH
                + "; the other workspace pages read the returned run from sessionStorage."),
        evidence=["frontend/src/app", "backend/app/api", "backend/app/orchestration", "backend/app/agents",
                  "backend/app/quant", "backend/app/grounding", "backend/app/rag", "backend/app/data",
                  "backend/app/schemas"],
    )
    d.width, d.height = 952, 524
    x0, w0, y0, h, gap = 64, 700, 12, 74, 10
    # call direction: each layer calls only the layers below it
    d.arrow([(28, y0 + 20), (28, y0 + 6 * (h + gap) - gap - 20)], label="calls", side="on")
    for i, (idx, name, comp, chips, note, focal) in enumerate(LAYERS):
        y = y0 + i * (h + gap)
        d.zone(x0, y, w0, h, f"{idx}  {name}", fill="#dae8fc" if focal else "#ffffff", shape="folder")
        lw = text_w(f"{idx}  {name}", 12, bold=True)
        d.tag_text(x0 + 10 + lw + 12, y + 31, comp, color=MUTED, layer="zones")
        d.tag_text(x0 + w0 - 10, y + 31, note, color=MUTED, anchor="end", layer="zones")
        cx = x0 + 12
        for c in chips:
            cw = r4(text_w(c, 12) + 30)
            d.chip(cx, y + 40, cw, c)
            cx += cw + 8
        if cx > x0 + w0:
            sdskit_warn(d, f"layer {name} chips end at {cx}")
    # contracts: one package used by L2-L6
    by = y0 + h + gap
    d.node(x0 + w0 + 24, by, 152, 5 * (h + gap) - gap, "Contracts", "app/schemas", sub2="Pydantic v2",
           tag="shared", kind="store", shape="folder")
    return d


def sdskit_warn(d, msg):
    import sdskit
    sdskit.WARN.append(f"[{d.slug}] {msg}")


# --------------------------------------------------------------------- 03
def d03() -> Diagram:
    d = Diagram(
        "deployment-diagram", 1280, 720,
        "Deployment (confirmed configuration)",
        "Where the advisor runs today: Next.js and the Python runtime on a developer workstation, two news "
        "jobs on GitHub-hosted runners, and Groq and Hugging Face as managed external services.",
        "SDS §3.3 · Deployment diagram",
        subtitle="Only the topology the repository configures. No production hosting, container image, "
                 "reverse proxy or database server exists in the code, so none is drawn.",
        caption="Figure 3.3 — Deployment diagram. Versions are the lower bounds in backend/requirements.txt "
                "and frontend/package.json, and the Python version used by the workflows. The API port "
                "is Uvicorn's default; it is not configured anywhere. The browser calls Uvicorn directly when "
                "NEXT_PUBLIC_DEMO_MODE=false and NEXT_PUBLIC_API_BASE_URL are set (the .env.example default is "
                "demo mode); CORS allows FRONTEND_ORIGINS, default http://localhost:3000 (the integration branch "
                "also admits http://127.0.0.1:3000).",
        status=("Status: confirmed by config. The browser-to-API call is on " + FE_BRANCH + ". A production "
                "deployment is not defined in the repository (not shown)."),
        evidence=["backend/API_IMPLEMENTATION_NOTES.md", "backend/app/main.py", "frontend/package.json",
                  "frontend/.env.example", ".github/workflows/news_rss_hourly.yml",
                  ".github/workflows/news_gdelt_backfill.yml", "backend/app/rag/store.py",
                  "backend/app/orchestration/composition.py"],
    )
    d.width, d.height = 1004, 548
    d.zone(8, 12, 576, 436, "Developer workstation, local", shape="node3d")
    d.zone(664, 12, 330, 188, "GitHub-hosted runner, ubuntu-latest", dashed=True)
    d.zone(664, 224, 330, 312, "Managed third-party cloud", dashed=True)

    d.arrow([(232, 100), (304, 100)], label="http :3000")
    d.arrow([(80, 132), (80, 248), (304, 248)], label="fetch :8000", seg=1)
    d.arrow([(304, 340), (232, 340)], label="file i/o")
    d.arrow([(564, 300), (684, 300)], label="https:443")
    d.arrow([(564, 376), (684, 376)], label="https:443")
    d.arrow([(940, 188), (940, 360)], label="https:443", side="left", at=212)

    d.node(24, 60, 208, 72, "Web Browser", "investor device", shape="node3d")
    d.node(304, 56, 260, 112, "Next.js dev server", "npm run dev", tag="executionEnvironment",
           align="top", shape="node3d")
    d.chip(312, 134, 232, "frontend · next dev", "15.5")
    d.node(304, 216, 260, 178, "Python 3.12 runtime", "backend/.venv", tag="executionEnvironment",
           kind="focal", align="top", shape="node3d")
    d.chip(312, 294, 232, "uvicorn app.main:app", ":8000")
    d.chip(312, 326, 232, "jobs.* (manual)", "cli")
    d.chip(312, 358, 232, "run_pipeline_demo", "cli")
    d.node(24, 300, 208, 128, "Local filesystem", "repository root", kind="store", align="top",
           shape="node3d")
    d.chip(32, 362, 180, "data/macro/*.parquet", "")
    d.chip(32, 394, 180, "data/rag/chroma", "≥0.5")
    d.node(684, 44, 280, 144, "Workflow runner", "Python 3.12 · HF_TOKEN secret", tag="vm",
           badge="cron", align="top", shape="node3d")
    d.chip(692, 122, 252, "jobs.news_rss", "hourly :23")
    d.chip(692, 154, 252, "jobs.news_gdelt", "daily 21:41 UTC")
    d.node(684, 252, 230, 96, "Groq Cloud", "OpenAI-compatible API", kind="external", align="top",
           shape="node3d")
    d.chip(692, 314, 202, "gpt-oss-120b", "GROQ_MODEL")
    d.node(684, 360, 290, 160, "Hugging Face Hub", "private dataset repo", kind="external", align="top",
           shape="node3d")
    d.chip(692, 422, 262, "fyp-psx-advisor/fyp-data", "dataset")
    d.chip(692, 454, 262, "company/  macro/  news/", "")
    d.chip(692, 486, 262, "pipeline_runs/", "")
    return d
