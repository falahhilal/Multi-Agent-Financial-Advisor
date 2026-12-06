"""Build every SDS diagram into docs/sds/diagrams/.

Usage (from docs/sds/build/):  python build.py [name-filter]
"""

import sys
from pathlib import Path

import sdskit

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "diagrams"

REGISTRY: list[tuple[str, str, str]] = []  # (relative output path, module, function)


def reg(path, module, fn):
    REGISTRY.append((path, module, fn))


reg("01-system-level-architecture.html", "d_arch", "d01")
reg("02-software-architecture.html", "d_arch", "d02")
reg("03-deployment-diagram.html", "d_arch", "d03")
reg("04-entity-relationship-diagram.html", "d_data", "d04")
reg("04a-erd-company-data.html", "d_data", "d04a")
reg("04b-erd-macro-sbp-data.html", "d_data", "d04b")
reg("04c-erd-news-data.html", "d_data", "d04c")
reg("04d-erd-run-record.html", "d_data", "d04d")
reg("05-class-diagram-orchestration.html", "d_class", "d05")
reg("05b-class-diagram-agents.html", "d_class", "d05b")
reg("05c-class-diagram-api.html", "d_class", "d05c")
reg("06-dfd-level-0.html", "d_flow", "d06")
reg("07a-dfd-level-1-data-preparation.html", "d_flow", "d07a")
reg("07b-dfd-level-1-recommendation-run.html", "d_flow", "d07b")
reg("08-sequence-diagrams/08a-api-create-run.html", "d_seq", "d08a")
reg("08-sequence-diagrams/08b-pipeline-step-order.html", "d_seq", "d08b")
reg("08-sequence-diagrams/08c-macro-analysis.html", "d_seq", "d08c")
reg("08-sequence-diagrams/08d-sector-analysis.html", "d_seq", "d08d")
reg("08-sequence-diagrams/08e-debate.html", "d_seq", "d08e")
reg("08-sequence-diagrams/08f-portfolio-construction.html", "d_seq", "d08f")
reg("09-state-transition-diagrams/09a-pipeline-step-state.html", "d_behaviour", "d09a")
reg("09-state-transition-diagrams/09b-debate-topic-state.html", "d_behaviour", "d09b")
reg("10-activity-diagrams/10a-end-to-end-run.html", "d_behaviour", "d10a")
reg("10-activity-diagrams/10b-risk-profiling.html", "d_behaviour", "d10b")
reg("10-activity-diagrams/10c-allocation-algorithm.html", "d_behaviour", "d10c")
reg("11-screen-navigation.html", "d_ui", "d11")
reg("13-domain-specific/13a-news-data-pipeline.html", "d_domain", "d13a")
reg("13-domain-specific/13b-rag-point-in-time-retrieval.html", "d_domain", "d13b")
reg("13-domain-specific/13c-claim-enforcement.html", "d_domain", "d13c")
reg("13-domain-specific/13d-profile-isolation-boundary.html", "d_domain", "d13d")


def main() -> int:
    flt = sys.argv[1] if len(sys.argv) > 1 else ""
    built = []
    for rel, mod, fn in REGISTRY:
        if flt and flt not in rel:
            continue
        m = __import__(mod)
        d = getattr(m, fn)()
        p = d.write(OUT / rel)
        built.append(p)
        print("built", p.relative_to(HERE.parent))
    for w in sdskit.WARN:
        print("WARN", w)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
