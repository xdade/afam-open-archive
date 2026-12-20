import argparse
import csv
import json
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from .model import Document, Query, Source
from .registry import Registry
from .storage import Archive, atomic_write


def main() -> int:
    p = argparse.ArgumentParser(prog="afam-archive")
    p.add_argument(
        "--archive", type=Path, default=Path.home() / ".local/share/afam-open-archive"
    )
    sub = p.add_subparsers(dest="command", required=True)
    d = sub.add_parser("detect")
    d.add_argument("url")
    for cmd in ("institutions", "sync"):
        s = sub.add_parser(cmd)
        s.add_argument("--provider", default="isidata")
        if cmd == "sync":
            s.add_argument("--institution", required=True)
            s.add_argument("--from", dest="start", type=date.fromisoformat)
            s.add_argument(
                "--to", dest="end", type=date.fromisoformat, default=date.today()
            )
            s.add_argument("--section")
            s.add_argument("--list-only", action="store_true")
    s = sub.add_parser("search")
    s.add_argument("text")
    s = sub.add_parser("export")
    s.add_argument("--format", choices=["json", "csv"], default="json")
    s.add_argument(
        "--inventory", choices=["versions", "publications"], default="versions"
    )
    sub.add_parser("verify")
    sub.add_parser("publications")
    a = p.parse_args()
    registry = Registry() if a.command in ("detect", "institutions", "sync") else None
    if a.command == "detect":
        assert registry is not None
        name, installed = registry.detect(a.url)
        print(json.dumps({"provider": name, "installed": installed}))
        return 0
    if a.command in ("institutions", "sync"):
        assert registry is not None
        provider = registry.providers.get(a.provider)
        if provider is None:
            p.error("Provider not installed: " + a.provider)
        if a.command == "institutions":
            print(json.dumps(provider.institutions(), ensure_ascii=False, indent=2))
            return 0
        archive = None if a.list_only else Archive(a.archive)
        errors: list[dict[str, str]] = []
        count = 0
        retried = 0
        outcomes = {"file": 0, "web": 0, "unavailable": 0}
        sources = [
            s
            for s in provider.sources(a.institution)
            if not a.section or s.section == a.section
        ]
        if not sources:
            p.error("No matching section")
        for source in sources:
            start = a.start
            if start is None:
                previous = (
                    None
                    if archive is None
                    else archive.db.execute(
                        "SELECT MAX(end) FROM (SELECT end FROM runs WHERE provider=? AND institution=? AND section=? AND ok=1 UNION ALL SELECT end FROM census_runs WHERE provider=? AND institution=? AND section=?)",
                        (a.provider, a.institution, source.section) * 2,
                    ).fetchone()[0]
                )
                if previous is None:
                    p.error("First sync requires --from")
                start = date.fromisoformat(previous) - timedelta(days=7)
            if start > a.end:
                p.error("Invalid date range")
            before = len(errors)
            try:
                docs = list(provider.list_documents(source, Query(start, a.end)))
                if any(doc.source != source for doc in docs):
                    raise ValueError("Provider returned an unexpected source")
                count += len(docs)
                if not a.list_only:
                    assert archive is not None
                    with archive.db:
                        for doc in docs:
                            archive.observe(a.provider, doc, "pending", commit=False)
                        archive.db.execute(
                            "INSERT INTO census_runs VALUES (?,?,?,?,?,?)",
                            (
                                a.provider,
                                a.institution,
                                source.section,
                                start.isoformat(),
                                a.end.isoformat(),
                                datetime.now(UTC).isoformat(),
                            ),
                        )
                    known = {doc.native_id for doc in docs}
                    for row in archive.db.execute(
                        "SELECT metadata FROM publications WHERE provider=? AND institution=? AND section=? AND status IN ('pending','unavailable')",
                        (a.provider, a.institution, source.section),
                    ):
                        meta = json.loads(row[0])
                        if meta["native_id"] not in known:
                            meta["source"] = Source(**meta["source"])
                            docs.append(Document(**meta))
                            retried += 1
                for doc in docs:
                    if a.list_only:
                        print(
                            json.dumps(
                                {
                                    "id": doc.native_id,
                                    "title": doc.title,
                                    "published": doc.published,
                                    "url": doc.url,
                                },
                                ensure_ascii=False,
                            )
                        )
                        continue
                    try:
                        assert archive is not None
                        download = provider.download(doc)
                        archive.store(a.provider, doc, download)
                        outcomes[download.kind] += 1
                    except Exception as exc:  # noqa: BLE001
                        assert archive is not None
                        archive.observe(a.provider, doc, "unavailable", error=str(exc))
                        outcomes["unavailable"] += 1
                        errors.append(
                            {
                                "section": source.section,
                                "id": doc.native_id,
                                "error": str(exc),
                            }
                        )
            except Exception as exc:  # noqa: BLE001
                errors.append({"section": source.section, "error": str(exc)})
            if not a.list_only:
                assert archive is not None
                with archive.db:
                    archive.db.execute(
                        "INSERT INTO runs VALUES (?,?,?,?,?,?,?)",
                        (
                            a.provider,
                            a.institution,
                            source.section,
                            start.isoformat(),
                            a.end.isoformat(),
                            datetime.now(UTC).isoformat(),
                            int(len(errors) == before),
                        ),
                    )
        report = {
            "documents": count,
            "retried": retried,
            "errors": errors,
            "list_only": a.list_only,
            "outcomes": outcomes,
        }
        print(json.dumps(report, ensure_ascii=False), file=sys.stderr)
        if not a.list_only:
            assert archive is not None
            atomic_write(
                archive.root / "last-report.json",
                json.dumps(report, ensure_ascii=False, indent=2).encode(),
            )
        return int(bool(errors))
    archive = Archive(a.archive)
    if a.command == "verify":
        failures = archive.verify()
        print(json.dumps({"corrupt_or_missing": failures}))
        return int(bool(failures))
    if a.command == "publications":
        print(json.dumps(archive.publications(), ensure_ascii=False, indent=2))
        return 0
    records = (
        archive.publications()
        if a.command == "export" and a.inventory == "publications"
        else archive.records()
    )
    if a.command == "search":
        records = [r for r in records if a.text.casefold() in r["metadata"].casefold()]
    if a.command == "export" and a.format == "csv":
        if records:
            writer = csv.DictWriter(sys.stdout, fieldnames=list(records[0]))
            writer.writeheader()
            writer.writerows(records)
    else:
        print(json.dumps(records, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
