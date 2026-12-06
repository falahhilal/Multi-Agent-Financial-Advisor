"""Section 3: system-level architecture, software architecture, deployment."""

from sdskit import (ACCENT, INK, MONO, MUTED, PAPER, SANS, SOFT, WHITE, Diagram,
                    acc, esc, ink, r4, text_w)

from d_ui import FE_BRANCH

STATUS_FE = ("Status: implemented. The Web Frontend calls the API for new-portfolio runs only on "
             + FE_BRANCH + "; its other pages show demo data.")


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
    d.zone(236, 72, 748, 512, "This repository")
    d.zone(1012, 92, 240, 312, "External services", label_right=True)

    d.arrow([(120, 120), (120, 100), (622, 100), (622, 120)], "muted", label="JSON over HTTP", at=430)
    d.arrow([(200, 156), (268, 156)], "muted", label="browses")
    d.arrow([(468, 156), (532, 156)], "muted", label="runs")
    d.arrow([(712, 156), (760, 156)], "muted", label="run")
    d.arrow([(960, 156), (1032, 156)], "link", label="prompts")
    d.arrow([(824, 192), (824, 400)], "muted", label="reads", side="right")
    d.arrow([(892, 192), (892, 336), (1032, 336)], "link", label="news tags", seg=1)
    d.arrow([(468, 436), (760, 436)], "muted", label="writes")
    d.arrow([(368, 472), (368, 552), (1176, 552), (1176, 372)], "link", label="upload", seg=1)
    d.arrow([(1088, 372), (1088, 452), (960, 452)], "muted", dashed=True, label="manual copy", seg=1)
    d.arrow([(200, 436), (268, 436)], "link", label="https")

    d.node(40, 120, 160, 72, "Retail Investor", "or API client", tag="ACTOR", kind="input")
    d.node(40, 400, 160, 72, "Data Publishers", "SBP · PSX · news · US", tag="EXTERNAL", kind="external")
    d.node(268, 120, 200, 72, "Web Frontend", "Next.js 15 · questionnaire", tag="UI")
    d.node(532, 120, 180, 72, "Advisor API", "FastAPI · /api/v1", tag="API")
    d.node(760, 120, 200, 72, "Recommendation Pipeline", "5 agents · quant · claims", tag="CORE", kind="focal")
    d.node(268, 400, 200, 72, "Ingestion Jobs", "backend/jobs · cron", tag="JOBS")
    d.node(760, 400, 200, 72, "Local Data Store", "data/ · Chroma index", tag="STORE", kind="store")
    d.node(1032, 120, 200, 72, "Groq LLM API", "gpt-oss-120b · HTTPS", tag="EXTERNAL", kind="external")
    d.node(1032, 300, 200, 72, "HF Dataset Hub", "fyp-psx-advisor/fyp-data", tag="EXTERNAL", kind="external")

    d.legend([("input", "actor"), ("backend", "component"), ("focal", "core pipeline"),
              ("store", "data store"), ("external", "external system"),
              ("line-muted", "call / read / write"), ("line-link", "https to external")])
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
        status=("Status: implemented. L1 calls L2 only from the create and analysis pages, on " + FE_BRANCH
                + "; its other pages show demo data."),
        evidence=["frontend/src/app", "backend/app/api", "backend/app/orchestration", "backend/app/agents",
                  "backend/app/quant", "backend/app/grounding", "backend/app/rag", "backend/app/data",
                  "backend/app/schemas"],
    )
    x0, w0, y0, h = 96, 968, 64, 76
    # direction indicator
    d.arrow([(56, y0 + 16), (56, y0 + 6 * h - 16)], "muted")
    d.tag_text(64, y0 + 3 * h + 4, "CALLS", anchor="start", size=8, ls="0.14em", color=SOFT)
    for i, (idx, name, comp, chips, note, focal) in enumerate(LAYERS):
        y = y0 + i * h
        fill = acc(0.07) if focal else (WHITE if i % 2 == 0 else "#f4f4f0")
        stroke = ACCENT if focal else ink(0.35)
        d.raw(f'<rect x="{x0}" y="{y}" width="{w0}" height="{h}" fill="{fill}" stroke="{stroke}" '
              f'stroke-width="{1.2 if focal else 1}"/>')
        d.tag_text(x0 + 16, y + h / 2 + 3, idx, color=ACCENT if focal else SOFT, size=8, ls="0.14em",
                   layer="nodes")
        d.raw(f'<text x="{x0 + 56}" y="{y + h / 2 - 2}" fill="{INK}" font-size="14" font-weight="600" '
              f'font-family="{SANS}">{esc(name)}</text>'
              f'<text x="{x0 + 56}" y="{y + h / 2 + 14}" fill="{MUTED}" font-size="9" '
              f'font-family="{MONO}">{esc(comp)}</text>')
        cx = x0 + 248
        for c in chips:
            cw = r4(text_w(c, 11) + 16)
            d.chip(cx, y + (h - 24) // 2, cw, c, accent=False)
            cx += cw + 8
        if cx > x0 + w0 - 150:
            sdskit_warn(d, f"layer {name} chips end at {cx}")
        d.raw(f'<text x="{x0 + w0 - 16}" y="{y + h / 2 + 3}" fill="{MUTED}" font-size="9" '
              f'font-family="{MONO}" text-anchor="end">{esc(note)}</text>')
    # contracts bar (cross-cutting)
    bx, by, bw, bh = 1096, y0 + h, 136, 5 * h
    d.node(bx, by, bw, bh, "Contracts", "app/schemas", sub2="Pydantic v2", tag="SHARED", kind="store")
    d.legend([("backend", "layer"), ("focal", "focal layer"), ("store", "shared contracts"),
              ("line-muted", "call direction")])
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
                "demo mode); CORS allows FRONTEND_ORIGINS, default http://localhost:3000.",
        status=("Status: confirmed by config. The browser-to-API call is on " + FE_BRANCH + ". A production "
                "deployment is not defined in the repository (not shown)."),
        evidence=["backend/API_IMPLEMENTATION_NOTES.md", "backend/app/main.py", "frontend/package.json",
                  "frontend/.env.example", ".github/workflows/news_rss_hourly.yml",
                  ".github/workflows/news_gdelt_backfill.yml", "backend/app/rag/store.py",
                  "backend/app/orchestration/composition.py"],
    )
    d.zone(40, 72, 744, 576, "Developer workstation · local", dashed=True)
    d.zone(840, 72, 400, 184, "GitHub-hosted runner · ubuntu-latest", dashed=True)
    d.zone(840, 296, 400, 352, "Managed third-party cloud", dashed=True)

    d.arrow([(232, 164), (304, 164)], "muted", label="http :3000")
    d.arrow([(152, 196), (152, 356), (304, 356)], "muted", label="fetch :8000", seg=1)
    d.arrow([(424, 440), (424, 488)], "muted", label="file i/o", side="right")
    d.arrow([(544, 352), (872, 352)], "link", label="https:443", at=780)
    d.arrow([(544, 400), (704, 400), (704, 536), (872, 536)], "link", label="https:443", seg=2)
    d.arrow([(1176, 232), (1176, 480)], "link", label="https:443", side="right", at=440)

    d.node(72, 132, 160, 64, "Web Browser", "investor device", kind="input", tag="CLIENT")
    d.node(304, 104, 240, 120, "Next.js dev server", "npm run dev", tag="PROCESS", align="top")
    d.chip(320, 180, 208, "frontend · next dev", "15.5")
    d.node(304, 272, 240, 168, "Python 3.12 runtime", "backend/.venv", tag="PROCESS", kind="focal",
           align="top")
    d.chip(320, 340, 208, "uvicorn app.main:app", ":8000")
    d.chip(320, 372, 208, "jobs.* (manual)", "cli")
    d.chip(320, 404, 208, "run_pipeline_demo", "cli")
    d.node(304, 488, 240, 136, "Local filesystem", "repository root", tag="STORAGE", kind="store",
           align="top")
    d.chip(320, 552, 208, "data/macro/*.parquet", "")
    d.chip(320, 584, 208, "data/rag/chroma", "≥0.5")
    d.node(872, 104, 336, 128, "Workflow runner", "Python 3.12 · HF_TOKEN secret", tag="VM",
           badge="CRON", align="top")
    d.chip(888, 168, 304, "jobs.news_rss", "hourly :23")
    d.chip(888, 198, 304, "jobs.news_gdelt", "daily 21:41 UTC")
    d.node(872, 328, 240, 96, "Groq Cloud", "OpenAI-compatible API", tag="MANAGED", kind="external",
           align="top")
    d.chip(888, 392, 208, "gpt-oss-120b", "GROQ_MODEL")
    d.node(872, 480, 336, 136, "Hugging Face Hub", "private dataset repo", tag="MANAGED", kind="external",
           align="top")
    d.chip(888, 544, 304, "fyp-psx-advisor/fyp-data", "dataset")
    d.chip(888, 576, 304, "company/ macro/ news/ pipeline_runs/", "")
    d.legend([("input", "client"), ("backend", "host process"), ("focal", "api runtime"),
              ("store", "local storage"), ("external", "managed service"),
              ("line-muted", "local call"), ("line-link", "crosses boundary")])
    return d
