"""Blocker precision and recall on the labelled synthetic fixture.

Positive class: a claim that should be blocked, i.e. gold_kind is numeric or
attributed and gold_supported is false. Predicted positive: the enforcement
layer blocked it.

Thresholds (fixed before the first run; regression floors, not a quality
claim):
* PRECISION_FLOOR = 0.80. A false block removes a correct sentence. It is
  logged and visible in the audit trail, so it is recoverable, but more than
  one in five blocks being wrong would make block-mode output unusable.
* RECALL_FLOOR = 0.60. v1 is a lexical matcher by design: it catches absent
  or altered numbers, missing or fabricated citations, and absent source
  names, but not a correct number or source used with the wrong meaning,
  subject or direction. The fixture deliberately includes such cases, so
  recall is bounded well below 1. The floor guards against regressions in
  what v1 is meant to catch; the semantic gap is a stated limitation.

The matcher was not tuned to the fixture. Results are printed (``-s``).
"""

from __future__ import annotations

from app.grounding import AgentText, ClaimRegistry, enforce

from .conftest import MODEL, NOW, load_fixture

PRECISION_FLOOR = 0.80
RECALL_FLOOR = 0.60


def test_blocker_precision_and_recall() -> None:
    passages, labelled = load_fixture()
    assert len(labelled) >= 40
    texts = [
        AgentText(agent="fixture", field_path=c["id"], text=c["text"],
                  cited_passage_ids=tuple(c["cited"]))
        for c in labelled
    ]
    result = enforce(texts, passages, "log_only", MODEL, NOW, ClaimRegistry())
    assert len(result.records) == len(labelled), "each fixture item must be one sentence"

    tp = fp = fn = tn = 0
    kind_agree = 0
    misses: list[str] = []
    for item, record in zip(labelled, result.records, strict=True):
        should = item["gold_kind"] in ("numeric", "attributed") and not item["gold_supported"]
        did = record.blocked
        kind_agree += record.claim.kind == item["gold_kind"]
        if should and did:
            tp += 1
        elif did:
            fp += 1
            misses.append(f"FP {item['id']} ({item['case']}): {record.verdict.reason}")
        elif should:
            fn += 1
            misses.append(f"FN {item['id']} ({item['case']}): kind={record.claim.kind}, "
                          f"{record.verdict.reason}")
        else:
            tn += 1

    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    print(f"\nclaims={len(labelled)} TP={tp} FP={fp} FN={fn} TN={tn}")
    print(f"precision={precision:.3f} (floor {PRECISION_FLOOR}) "
          f"recall={recall:.3f} (floor {RECALL_FLOOR})")
    print(f"kind agreement with gold: {kind_agree}/{len(labelled)}")
    for line in misses:
        print("  " + line)

    assert precision >= PRECISION_FLOOR
    assert recall >= RECALL_FLOOR
