## 0.1.2

- Distinguish ISIDATA assistance responses from institution mismatches. Keep fail-closed behavior.

# Changelog

## 0.1.0 — experimental candidate
Core, ISIDATA adapter, local archive and CLI.

## 0.1.1
- Add publication inventory, including unavailable resources and external HTML snapshots.
- Preserve existing content versions during additive SQLite migration.
- Separate ISIDATA hidden parent-category code from title.
- Exclude institutions labelled reserved or test.
- Report acquisition outcomes separately from object integrity.
- Content versions are deduplicated by publication and hash; latest metadata is in publications.

## 0.2.0
- Separate census checkpoints from download outcomes and retry outstanding references.
- Atomic object/report writes, bounded listings, public HTTPS redirect checks.
- Add publication inventory export and non-writing explicit list-only queries.
- Cache institution directory per provider instance; move detection signatures into package data.
- Preserve old archive schema and content versions.

### Quality revision (RC2)
- Centralize lint and type-check settings; exclude generated build trees.
- Extend annotations and check untyped function bodies.
- Configure a twelve-combination CI matrix and separate quality job.
- Local validation on macOS/Python 3.14: Ruff lint and format, mypy (6 source files), package installation and 9 pytest tests passed. Cross-platform CI pending.
