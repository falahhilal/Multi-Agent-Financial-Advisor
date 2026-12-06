"""Section 8.1: screen navigation, drawn from the Next.js routes. Section 8.2 (UI design) uses real
screenshots of the running frontend, kept in docs/sds/diagrams/12-ui-design/."""

from sdskit import (ACCENT, INK, MONO, MUTED, PAPER, SANS, SOFT, WHITE, WARN, Diagram, acc, esc, ink,
                    mlabel, seq_note, text_w)

FE_BRANCH = "branch feature/frontend-integration, commit 646287c"
DEMO = (f"Create portfolio and Analysis call the backend API ({FE_BRANCH}); the other pages render "
        "demo-data.ts.")


# ===================================================================== 11 navigation
def d11() -> Diagram:
    d = Diagram(
        "screen-navigation", 960, 568,
        "Screen navigation map",
        "Navigation between the seven routes of the Next.js frontend: the public landing page, and the six "
        "workspace pages reached through the shared sidebar.",
        "SDS §8.1 · Screen navigation",
        subtitle="Every /app page shares one AppShell: a sidebar with five workspace links and a developer "
                 "link, and a top bar with a breadcrumb. There is no sign-in or account step.",
        caption="Figure 8.1 — Screen navigation (frontend/src/app). Arrows from the sidebar are its links; "
                "the other arrows are in-page links. \"Sign in\" is a plain link to /app: no authentication "
                "exists. The wizard's last step posts the answers to POST /api/v1/runs, keeps the returned run "
                "in sessionStorage and then opens /app/analysis.",
        status="Status: implemented. " + DEMO,
        evidence=["frontend/src/app/page.tsx", "frontend/src/app/app/layout.tsx",
                  "frontend/src/components/app-shell.tsx", "frontend/src/app/app/create/page.tsx",
                  "frontend/src/app/app/analysis/page.tsx", "frontend/src/app/app/page.tsx"],
    )
    d.zone(24, 24, 492, 522, "Workspace /app/* · AppShell", label_right=True)
    d.zone(680, 168, 240, 150, "Public")
    rows = [("Overview", "/app", "sample data"), ("My portfolio", "/app/portfolio", "allocation table"),
            ("Create portfolio", "/app/create", "4-step wizard"),
            ("Analysis & debate", "/app/analysis", "returned run"),
            ("Audit trail", "/app/audit", None), ("Run inspector", "/app/runs", "planned")]
    for i, (name, route, sub) in enumerate(rows):
        y = 58 + 80 * i + (16 if i >= 3 else 0)
        d.arrow([(200, y + 28), (300, y + 28)])
        d.node(300, y, 200, 56, name, route, sub2=sub, kind="focal" if i == 2 else "backend", shape="rounded")
    d.node(40, 58, 160, 472, "Sidebar", "Workspace: 5 links", sub2="Developer: 1 link", tag="APPSHELL",
           shape="rounded")
    d.arrow([(800, 198), (800, 86), (500, 86)], label="sign in", seg=1, at=600)
    d.arrow([(700, 230), (500, 230)], label="get started", at=600)
    d.arrow([(700, 278), (640, 278), (640, 422), (500, 422)], label="audit link", seg=2, at=570)
    d.arrow([(400, 254), (400, 314)])
    mlabel(d, 410, 289, "step 4: Generate recommendation", anchor="start")
    d.node(700, 198, 200, 96, "Landing", "/", sub2="marketing page", kind="input", shape="rounded")
    seq_note(d, 664, 340, 272, ["In-page links (not drawn):",
                                "Overview → Create, Portfolio,",
                                "  Analysis",
                                "Portfolio → Create",
                                "Create → Overview (back)",
                                "Analysis (no run yet) → Create",
                                "Run inspector → Overview",
                                "",
                                "Landing CTAs \"Get started\" and",
                                "\"Build your portfolio\" both",
                                "go to /app/create."])
    return d


# ===================================================================== wireframe kit


























# ===================================================================== 12 wireframes












