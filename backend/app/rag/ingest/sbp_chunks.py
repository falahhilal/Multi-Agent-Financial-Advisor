"""Read the processed SBP document chunks and describe them for indexing.

The chunks are used exactly as produced by ``jobs/macro_sbp_documents.py``;
nothing here splits or merges text. ``published_at`` is read as UTC (a naive
column is taken to be UTC, as the producing job documents). A null
``published_at`` stays null: it is never inferred from ``event_date``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import BaseModel, ConfigDict

from app.schemas.common import NonEmptyString, SourceCitation

from ..store import IndexRecord, MetadataValue

REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_CHUNKS_PATH = (
    REPO_ROOT / "data" / "macro" / "sbp_documents" / "processed" / "chunks.parquet"
)
NAMESPACE = "macro_sbp"
REQUIRED_COLUMNS: tuple[str, ...] = (
    "chunk_id",
    "doc_id",
    "doc_type",
    "event_date",
    "published_at",
    "published_at_basis",
    "pdf_page",
    "section_heading",
    "text",
    "source_file",
    "file_sha256",
)


class SbpChunk(BaseModel):
    """One processed SBP chunk. Columns beyond REQUIRED_COLUMNS are ignored."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    chunk_id: NonEmptyString
    doc_id: NonEmptyString
    doc_type: NonEmptyString
    event_date: date | None
    published_at: datetime | None
    published_at_basis: str | None
    pdf_page: int | None
    section_heading: str | None
    text: NonEmptyString
    source_file: NonEmptyString
    file_sha256: NonEmptyString


def _optional(value: Any) -> Any:
    return None if value is None or pd.isna(value) else value


def load_sbp_chunks(path: Path = DEFAULT_CHUNKS_PATH) -> list[SbpChunk]:
    """Read the chunk parquet into typed records, in file order."""
    frame = pd.read_parquet(path)
    missing = [c for c in REQUIRED_COLUMNS if c not in frame.columns]
    if missing:
        raise ValueError(f"{path} is missing columns: {missing}")
    if frame["chunk_id"].duplicated().any():
        dupes = sorted(frame.loc[frame["chunk_id"].duplicated(), "chunk_id"].unique())
        raise ValueError(f"{path} has duplicate chunk_ids: {dupes[:5]}")

    published = pd.to_datetime(frame["published_at"], utc=True)
    event = pd.to_datetime(frame["event_date"])
    chunks: list[SbpChunk] = []
    for i, row in enumerate(frame.itertuples(index=False)):
        page = _optional(row.pdf_page)
        published_at = _optional(published.iloc[i])
        event_date = _optional(event.iloc[i])
        chunks.append(
            SbpChunk(
                chunk_id=str(row.chunk_id),
                doc_id=str(row.doc_id),
                doc_type=str(row.doc_type),
                event_date=event_date.date() if event_date is not None else None,
                published_at=(
                    published_at.to_pydatetime() if published_at is not None else None
                ),
                published_at_basis=_optional(row.published_at_basis),
                pdf_page=int(page) if page is not None else None,
                section_heading=_optional(row.section_heading),
                text=str(row.text),
                source_file=str(row.source_file),
                file_sha256=str(row.file_sha256),
            )
        )
    return chunks


def source_name_for(chunk: SbpChunk) -> str:
    """Human-readable source label, e.g. ``SBP mps 2015-03-21``."""
    when = chunk.event_date.isoformat() if chunk.event_date else chunk.doc_id
    return f"SBP {chunk.doc_type} {when}"


def citation_for_chunk(chunk: SbpChunk, retrieved_at: datetime) -> SourceCitation:
    return SourceCitation(
        source_id=chunk.chunk_id,
        source_name=source_name_for(chunk),
        url=None,
        published_at=chunk.published_at,
        retrieved_at=retrieved_at,
    )


def chunk_config_hash(chunks: Iterable[SbpChunk]) -> str:
    """SHA-256 over the chunk set as indexed: id, document, text digest,
    publication time and source file digest, in chunk_id order. Any change to
    the chunks (re-chunking, a corrected date, a new PDF) changes the hash."""
    digest = hashlib.sha256()
    for chunk in sorted(chunks, key=lambda c: c.chunk_id):
        line = json.dumps(
            [
                chunk.chunk_id,
                chunk.doc_id,
                hashlib.sha256(chunk.text.encode("utf-8")).hexdigest(),
                chunk.published_at.isoformat() if chunk.published_at else None,
                chunk.file_sha256,
            ]
        )
        digest.update(line.encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def to_index_records(chunks: Iterable[SbpChunk]) -> list[IndexRecord]:
    records: list[IndexRecord] = []
    for chunk in chunks:
        extra: dict[str, MetadataValue] = {
            "doc_id": chunk.doc_id,
            "doc_type": chunk.doc_type,
            "event_date": chunk.event_date.isoformat() if chunk.event_date else "",
            "published_at_basis": chunk.published_at_basis or "",
            "pdf_page": chunk.pdf_page if chunk.pdf_page is not None else -1,
            "section_heading": chunk.section_heading or "",
            "file_sha256": chunk.file_sha256,
        }
        records.append(
            IndexRecord(
                record_id=chunk.chunk_id,
                text=chunk.text,
                source_name=source_name_for(chunk),
                published_at=chunk.published_at,
                url=None,
                extra=extra,
            )
        )
    return records
