from pathlib import Path
from typing import ClassVar

from afam_archive.model import Download, Source
from afam_archive.registry import Registry
from afam_archive.storage import Archive
from afam_archive_isidata import parse

SOURCE = Source(
    "https://servizi1.isidata.net/albopretorio/docindex/DOC.aspx",
    "TEST",
    "albopretorio",
)
HTML = """<table><tr><td>Doc. #1</td><td><a href="Download.aspx?IDDoc=1&amp;Ist=TEST">scarica</a></td></tr><tr><td>Oggetto</td><td>Example</td></tr><tr><td>Data pubblicazione</td><td>30/11/2026 12:00:00</td></tr><tr><td>Categoria</td><td>Example category</td></tr></table>"""


def test_parse():
    docs = parse(HTML, SOURCE)
    assert len(docs) == 1 and docs[0].title == "Example"


def test_storage(tmp_path: Path):
    archive = Archive(tmp_path)
    doc = parse(HTML, SOURCE)[0]
    first = Download(b"first", "application/octet-stream", "example")
    archive.store("synthetic", doc, first)
    archive.store("synthetic", doc, first)
    assert len(archive.records()) == 1
    digest = archive.store(
        "synthetic", doc, Download(b"second", "application/octet-stream", "example")
    )
    assert len(archive.records()) == 2 and not archive.verify()
    (tmp_path / "objects" / digest[:2] / digest).write_bytes(b"bad")
    assert archive.verify() == [digest]


def test_registry():
    class Synthetic:
        def detect(self, url):
            return url == "https://example.org"

    registry = Registry()
    registry.providers["synthetic"] = Synthetic()
    assert registry.detect("https://example.org") == ("synthetic", True)
    assert registry.detect("https://ww2.gazzettaamministrativa.it/x") == (
        "gazzetta",
        False,
    )
    assert registry.detect("https://isidata.net.example.org") == ("unknown", False)


def test_category_code():
    docs = parse(
        HTML.replace(
            "Example</td>",
            'Example 2026<span id="x_lblPadre" style="display:none">66</span></td>',
        ),
        SOURCE,
    )
    assert docs[0].title == "Example 2026"
    assert docs[0].category_code == "66"


def test_migration_and_observations(tmp_path):
    import hashlib
    import json
    import sqlite3
    from dataclasses import asdict

    doc = parse(HTML, SOURCE)[0]
    content = b"original"
    digest = hashlib.sha256(content).hexdigest()
    db = sqlite3.connect(tmp_path / "index.sqlite3")
    db.execute(
        "CREATE TABLE versions(provider TEXT,institution TEXT,section TEXT,native_id TEXT,sha256 TEXT,metadata TEXT,filename TEXT,content_type TEXT,acquired TEXT,PRIMARY KEY(provider,institution,section,native_id,sha256,metadata))"
    )
    metadata = asdict(doc)
    metadata.pop("category_code")
    db.execute(
        "INSERT INTO versions VALUES (?,?,?,?,?,?,?,?,?)",
        (
            "synthetic",
            "TEST",
            "albopretorio",
            "1",
            digest,
            json.dumps(metadata),
            "original",
            "application/octet-stream",
            "2026-01-01",
        ),
    )
    db.commit()
    db.close()
    path = tmp_path / "objects" / digest[:2] / digest
    path.parent.mkdir(parents=True)
    path.write_bytes(content)
    archive = Archive(tmp_path)
    assert len(archive.publications()) == 1
    archive.store(
        "synthetic", doc, Download(content, "application/octet-stream", "original")
    )
    assert len(archive.records()) == 1
    archive.observe("synthetic", doc, "unavailable", error="HTTP 404")
    assert archive.publications()[0]["status"] == "unavailable"
    assert not archive.verify()
    archive.store(
        "synthetic",
        doc,
        Download(
            b"<html>example</html>",
            "text/html",
            "snapshot.html",
            "https://example.org",
            "web",
        ),
    )
    assert archive.publications()[0]["status"] == "web"
    assert len(archive.records()) == 2


def test_response_validation():
    import pytest
    from afam_archive_isidata import validate_response

    valid = '<title>Albo Pretorio</title><input type="hidden" name="Istituto_VI" value="TEST">'
    assert validate_response(valid, "TEST", "selection").fields["Istituto_VI"] == "TEST"
    with pytest.raises(ValueError, match="assistance page during filtered query"):
        validate_response(
            "<title> Assistenza - Albo Pretorio ISIDATA </title>",
            "TEST",
            "filtered query",
        )
    with pytest.raises(ValueError, match="Institution mismatch"):
        validate_response(valid, "OTHER", "filtered query")


def test_public_redirect(monkeypatch):
    import socket

    import pytest
    from afam_archive_isidata import public_https

    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("127.0.0.1", 443))]
    )
    for url in (
        "https://example.org",
        "http://example.org",
        "https://user@example.org",
        "https://example.org:8080",
    ):
        with pytest.raises(ValueError):
            public_https(url)


def test_census_checkpoint_and_retry(tmp_path, monkeypatch, capsys):
    import sys

    from afam_archive import cli

    doc = parse(HTML, SOURCE)[0]

    class Fake:
        def sources(self, institution):
            return [SOURCE]

        def list_documents(self, source, query):
            return [doc] if query.start.isoformat() == "2026-11-01" else []

        def download(self, document):
            raise ValueError("HTTP 404")

    class FakeRegistry:
        providers: ClassVar = {"isidata": Fake()}

    monkeypatch.setattr(cli, "Registry", FakeRegistry)
    args = [
        "afam-archive",
        "--archive",
        str(tmp_path),
        "sync",
        "--institution",
        "TEST",
        "--to",
        "2026-12-20",
    ]
    monkeypatch.setattr(sys, "argv", args + ["--from", "2026-11-01"])
    assert cli.main() == 1
    archive = Archive(tmp_path)
    assert (
        archive.db.execute("SELECT end FROM census_runs").fetchone()[0] == "2026-12-20"
    )
    monkeypatch.setattr(sys, "argv", args)
    assert cli.main() == 1
    assert archive.publications()[0]["status"] == "unavailable"
    assert archive.db.execute("SELECT COUNT(*) FROM census_runs").fetchone()[0] == 2


def test_list_only_no_archive(tmp_path, monkeypatch):
    import sys

    from afam_archive import cli

    class Fake:
        def sources(self, institution):
            return [SOURCE]

        def list_documents(self, source, query):
            return parse(HTML, SOURCE)

    class FakeRegistry:
        providers: ClassVar = {"isidata": Fake()}

    monkeypatch.setattr(cli, "Registry", FakeRegistry)
    target = tmp_path / "absent"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "afam-archive",
            "--archive",
            str(target),
            "sync",
            "--institution",
            "TEST",
            "--from",
            "2026-11-01",
            "--to",
            "2026-12-20",
            "--list-only",
        ],
    )
    assert cli.main() == 0
    assert not target.exists()
