import hashlib
import json
import os
import re
import sqlite3
import tempfile
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from .model import Document, Download


def atomic_write(path: Path, content: bytes) -> None:
    """Publish complete bytes only; temporary files stay on the same filesystem."""
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


class Archive:
    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(root / "index.sqlite3")
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA busy_timeout=10000")
        self.db.executescript(
            """CREATE TABLE IF NOT EXISTS versions(provider TEXT, institution TEXT, section TEXT, native_id TEXT, sha256 TEXT, metadata TEXT, filename TEXT, content_type TEXT, acquired TEXT, PRIMARY KEY(provider,institution,section,native_id,sha256,metadata)); CREATE TABLE IF NOT EXISTS runs(provider TEXT,institution TEXT,section TEXT, start TEXT,end TEXT,finished TEXT,ok INTEGER);"""
        )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS publications(provider TEXT, institution TEXT, section TEXT, native_id TEXT, metadata TEXT, status TEXT, final_url TEXT, error TEXT, checked TEXT, PRIMARY KEY(provider,institution,section,native_id))"
        )
        with self.db:
            self.db.execute(
                """INSERT OR IGNORE INTO publications SELECT provider,institution,section,native_id,metadata,'file','','',acquired FROM versions ORDER BY acquired DESC"""
            )
        with self.db:
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS census_runs(provider TEXT,institution TEXT,section TEXT,start TEXT,end TEXT,finished TEXT)"
            )

    def observe(
        self,
        provider: str,
        doc: Document,
        status: str,
        final_url: str = "",
        error: str = "",
        *,
        commit: bool = True,
    ) -> None:
        self.db.execute(
            """INSERT INTO publications VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(provider,institution,section,native_id) DO UPDATE SET metadata=excluded.metadata,status=excluded.status,final_url=excluded.final_url,error=excluded.error,checked=excluded.checked""",
            (
                provider,
                doc.source.institution,
                doc.source.section,
                doc.native_id,
                json.dumps(asdict(doc), ensure_ascii=False, sort_keys=True),
                status,
                final_url,
                error,
                datetime.now(UTC).isoformat(),
            ),
        )
        if commit:
            self.db.commit()

    def publications(self) -> list[dict[str, str]]:
        return [
            dict(row)
            for row in self.db.execute(
                "SELECT * FROM publications ORDER BY section,native_id"
            )
        ]

    def store(self, provider: str, doc: Document, download: Download) -> str:
        digest = hashlib.sha256(download.content).hexdigest()
        path = self.root / "objects" / digest[:2] / digest
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError("Existing object corrupt")
        else:
            atomic_write(path, download.content)
        existing = self.db.execute(
            "SELECT metadata FROM versions WHERE provider=? AND institution=? AND section=? AND native_id=? AND sha256=?",
            (
                provider,
                doc.source.institution,
                doc.source.section,
                doc.native_id,
                digest,
            ),
        ).fetchall()
        if existing:
            self.observe(provider, doc, download.kind, download.final_url or doc.url)
            return digest
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO versions VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    provider,
                    doc.source.institution,
                    doc.source.section,
                    doc.native_id,
                    digest,
                    json.dumps(asdict(doc), ensure_ascii=False, sort_keys=True),
                    download.filename,
                    download.content_type,
                    datetime.now(UTC).isoformat(),
                ),
            )
            self.observe(
                provider,
                doc,
                download.kind,
                download.final_url or doc.url,
                commit=False,
            )
        return digest

    def records(self) -> list[dict[str, str]]:
        return [
            dict(row)
            for row in self.db.execute("SELECT * FROM versions ORDER BY acquired DESC")
        ]

    def verify(self) -> list[str]:
        failures = []
        for (digest,) in self.db.execute("SELECT DISTINCT sha256 FROM versions"):
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                failures.append(digest)
                continue
            path = self.root / "objects" / digest[:2] / digest
            if (
                not path.is_file()
                or hashlib.sha256(path.read_bytes()).hexdigest() != digest
            ):
                failures.append(digest)
        return failures
