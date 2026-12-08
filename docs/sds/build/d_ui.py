"""Section 8.1: screen navigation, drawn from the Next.js routes. Section 8.2 (UI design) uses real
screenshots of the running frontend, kept in docs/sds/diagrams/12-ui-design/."""

from sdskit import (ACCENT, INK, MONO, MUTED, PAPER, SANS, SOFT, WHITE, WARN, Diagram, acc, esc, ink,
                    mlabel, seq_note, text_w)

FE_BRANCH = "branch feature/frontend-integration, commit ffcf76f"
DEMO = (f"Create portfolio calls the backend API and every other workspace page reads the returned run "
        f"from sessionStorage ({FE_BRANCH}).")


# ===================================================================== 11 navigation
def d11() -> Diagram:
    d = Diagram(
        "screen-navigation", 960, 568,
        "Screen navigation map",
        "Navigation between the eight routes of the Next.js frontend: the public landing page, and the seven "
        "workspace pages reached through the shared sidebar.",
        "SDS §8.1 · Screen navigation",
        subtitle="Every /app page shares one AppShell: a sidebar with five workspace links, a developer link "
                 "and a help link, and a top bar with a breadcrumb. There is no sign-in or account step.",
        caption="Figure 8.1 — Screen navigation (frontend/src/app). Arrows from the sidebar are its links; "
                "the other arrows are in-page links. \"Open workspace\" is a plain link to /app: no authentication "
                "exists. The wizard's last step posts the answers to POST /api/v1/runs, keeps the returned run "
                "in sessionStorage and then opens /app/analysis.",
        status="Status: implemented. " + DEMO,
        evidence=["frontend/src/app/page.tsx", "frontend/src/app/app/layout.tsx",
                  "frontend/src/components/app-shell.tsx", "frontend/src/app/app/create/page.tsx",
                  "frontend/src/app/app/analysis/page.tsx", "frontend/src/app/app/page.tsx"],
    )
    d.zone(24, 24, 492, 530, "Workspace /app/* · AppShell", label_right=True)
    d.zone(680, 168, 240, 150, "Public")
    rows = [("Overview", "/app", "latest run summary"), ("My portfolio", "/app/portfolio", "run allocation"),
            ("Create portfolio", "/app/create", "4-step wizard"),
            ("Analysis & debate", "/app/analysis", "returned run"),
            ("Audit trail", "/app/audit", "run audit entries"), ("Run inspector", "/app/runs", "run metadata"),
            ("How it works", "/app/how-it-works", "explainer")]
    ys = [50 + 68 * i + (18 if i >= 3 else 0) for i in range(len(rows))]
    for i, ((name, route, sub), y) in enumerate(zip(rows, ys)):
        d.arrow([(200, y + 28), (300, y + 28)])
        d.node(300, y, 200, 56, name, route, sub2=sub, kind="focal" if i == 2 else "backend", shape="rounded")
    d.node(40, 50, 160, 482, "Sidebar", "Workspace: 5 links", sub2="Developer, help: 2", tag="APPSHELL",
           shape="rounded")
    d.arrow([(800, 198), (800, ys[0] + 28), (500, ys[0] + 28)], label="open workspace", seg=1, at=600)
    d.arrow([(700, ys[2] + 28), (500, ys[2] + 28)], label="get started", at=600)
    d.arrow([(700, 278), (640, 278), (640, ys[4] + 28), (500, ys[4] + 28)], label="audit link", seg=2, at=570)
    d.arrow([(400, ys[2] + 56), (400, ys[3])])
    mlabel(d, 410, (ys[2] + 56 + ys[3]) / 2, "step 4: Generate recommendation", anchor="start")
    d.node(700, 198, 200, 96, "Landing", "/", sub2="marketing page", kind="input", shape="rounded")
    seq_note(d, 664, 340, 272, ["In-page links (not drawn):",
                                "Overview → Create, Portfolio,",
                                "  Analysis, Run inspector",
                                "Portfolio, Analysis, Audit,",
                                "  How it works → Create",
                                "Create → Overview (back)",
                                "Run inspector → Overview",
                                "",
                                "Landing CTAs \"Get started\" and",
                                "\"Build your portfolio\" both",
                                "go to /app/create."])
    return d


# ===================================================================== wireframe kit


























# ===================================================================== 12 wireframes












