"""In-memory, append-only claim registry.

There is no method to update, replace or delete a record, and the read
methods return tuples of frozen models. Nothing is written to disk unless
``write_jsonl`` is called; it opens the file in append mode and never
truncates or rewrites existing lines.
"""

from __future__ import annotations

from pathlib import Path

from .models import ClaimRecord, PassageIdViolation


class ClaimRegistry:
    __slots__ = ("_records", "_violations")

    def __init__(self) -> None:
        self._records: list[ClaimRecord] = []
        self._violations: list[PassageIdViolation] = []

    def append(self, record: ClaimRecord) -> None:
        if not isinstance(record, ClaimRecord):
            raise TypeError("ClaimRegistry.append takes a ClaimRecord")
        self._records.append(record)

    def append_violation(self, violation: PassageIdViolation) -> None:
        if not isinstance(violation, PassageIdViolation):
            raise TypeError("ClaimRegistry.append_violation takes a PassageIdViolation")
        self._violations.append(violation)

    def records(self) -> tuple[ClaimRecord, ...]:
        return tuple(self._records)

    def violations(self) -> tuple[PassageIdViolation, ...]:
        return tuple(self._violations)

    def __len__(self) -> int:
        return len(self._records)

    def write_jsonl(self, path: str | Path) -> int:
        """Append every claim record, then every violation, one JSON object
        per line, tagged with ``record_type``. Returns lines written. Each
        call appends the registry's full contents, so call it once per run."""
        lines = [
            '{"record_type":"claim","data":' + r.model_dump_json() + "}"
            for r in self._records
        ] + [
            '{"record_type":"passage_id_violation","data":' + v.model_dump_json() + "}"
            for v in self._violations
        ]
        with Path(path).open("a", encoding="utf-8", newline="\n") as handle:
            handle.writelines(line + "\n" for line in lines)
        return len(lines)
