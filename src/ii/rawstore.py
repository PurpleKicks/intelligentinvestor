from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from .config import get_settings

META_SUFFIX = ".meta.json"


@dataclass(frozen=True)
class RawRef:
    """A raw object written to the local raw zone.

    relative_path is relative to DATA_DIR and mirrors the future S3 key exactly:
        raw/{source}/{dataset}/as_of={date}/{sha256}.{ext}
    """

    source: str
    dataset: str
    as_of: date
    url: str
    http_status: int | None
    etag: str | None
    sha256: str
    bytes: int
    relative_path: str
    retrieved_at: datetime
    existed: bool

    @property
    def local_path(self) -> Path:
        return get_settings().data_dir / self.relative_path


def _atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_bytes(content)
    os.replace(tmp, path)


def write_raw(
    *,
    source: str,
    dataset: str,
    as_of: date,
    content: bytes,
    url: str,
    http_status: int | None = None,
    etag: str | None = None,
    ext: str = "json",
) -> RawRef:
    """Write an immutable payload. Re-writing identical bytes is a no-op —
    globally, across as_of partitions: the same content hash is stored
    exactly once per (source, dataset), so periodic re-ingests of
    unchanged payloads (weekly trials/SEC refreshes) cannot duplicate
    files or catalog rows over time."""
    settings = get_settings()
    digest = hashlib.sha256(content).hexdigest()
    ext_clean = ext.lstrip(".")
    dataset_root = settings.data_dir / "raw" / source / dataset
    existing = next(dataset_root.glob(f"as_of=*/{digest}.{ext_clean}"), None)
    if existing is not None:
        rel = existing.relative_to(settings.data_dir)
        path = existing
        existed = True
    else:
        rel = (
            Path("raw")
            / source
            / dataset
            / f"as_of={as_of.isoformat()}"
            / f"{digest}.{ext_clean}"
        )
        path = settings.data_dir / rel
        existed = path.exists()
        if not existed:
            _atomic_write(path, content)

    retrieved_at = datetime.now(UTC)
    meta_path = path.with_name(path.name + META_SUFFIX)
    if not meta_path.exists():
        meta = {
            "source": source,
            "dataset": dataset,
            "as_of": as_of.isoformat(),
            "url": url,
            "http_status": http_status,
            "etag": etag,
            "sha256": digest,
            "bytes": len(content),
            "relative_path": str(rel),
            "retrieved_at": retrieved_at.isoformat(),
        }
        _atomic_write(meta_path, json.dumps(meta, indent=2).encode())

    return RawRef(
        source=source,
        dataset=dataset,
        as_of=as_of,
        url=url,
        http_status=http_status,
        etag=etag,
        sha256=digest,
        bytes=len(content),
        relative_path=str(rel),
        retrieved_at=retrieved_at,
        existed=existed,
    )


def record_raw(conn, ref: RawRef, run_id: str | None) -> None:
    """Idempotently record a raw object in the catalog."""
    conn.execute(
        """
        insert into raw_object
          (run_id, source, dataset, as_of, url, http_status, etag, sha256, bytes,
           relative_path, retrieved_at)
        values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        on conflict (relative_path) do nothing
        """,
        (
            run_id,
            ref.source,
            ref.dataset,
            ref.as_of,
            ref.url,
            ref.http_status,
            ref.etag,
            ref.sha256,
            ref.bytes,
            ref.relative_path,
            ref.retrieved_at,
        ),
    )
