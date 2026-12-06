"""Section 8.1: screen navigation, drawn from the Next.js routes. Section 8.2 (UI design) uses real
screenshots of the running frontend, kept in docs/sds/diagrams/12-ui-design/."""

from sdskit import (ACCENT, INK, MONO, MUTED, PAPER, SANS, SOFT, WHITE, WARN, Diagram, acc, esc, ink,
                    mlabel, seq_note, text_w)

FE_BRANCH = "branch feature/frontend-integration, commit 646287c, not yet merged into main"
DEMO = (f"Create portfolio and Analysis call the backend API ({FE_BRANCH}); the other pages render "
        "demo-data.ts.")


# ===================================================================== 11 navigation
def d11() -> Diagram:
    d = Diagram(
        "screen-navigation", 1280, 680,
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
    d.zone(340, 64, 640, 552, "Workspace /app/* · AppShell", label_right=True)
    d.zone(1020, 216, 236, 160, "Public")
    rows = [("Overview", "/app", "demo dashboard"), ("My portfolio", "/app/portfolio", "allocation table"),
            ("Create portfolio", "/app/create", "4-step wizard"),
            ("Analysis & debate", "/app/analysis", "returned run"),
            ("Audit trail", "/app/audit", None), ("Run inspector", "/app/runs", "developer placeholder")]
    for i, (name, route, sub) in enumerate(rows):
        y = 88 + 88 * i
        d.arrow([(560, y + 32), (720, y + 32)], "muted")
        d.node(720, y, 220, 64, name, route, sub2=sub, kind="focal" if i == 2 else "backend")
    d.node(360, 88, 200, 504, "Sidebar", "WORKSPACE: 5 links", sub2="DEVELOPER: 1 link", tag="APPSHELL")
    d.arrow([(1140, 248), (1140, 120), (940, 120)], "muted", label="sign in", seg=1)
    d.arrow([(1040, 296), (940, 296)], "accent", label="get started")
    d.arrow([(1140, 344), (1140, 472), (940, 472)], "muted", label="audit link", seg=1)
    d.arrow([(830, 328), (830, 352)], "muted")
    mlabel(d, 838, 344, "step 4: Generate recommendation", anchor="start", size=8)
    d.node(1040, 248, 200, 96, "Landing", "/", sub2="marketing page", kind="input")
    seq_note(d, 40, 88, 280, ["In-page links (not drawn):",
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
    d.legend([("input", "public page"), ("backend", "workspace page"), ("focal", "wizard"),
              ("line-muted", "link"), ("line-accent", "primary call to action")])
    return d


# ===================================================================== wireframe kit


























# ===================================================================== 12 wireframes












