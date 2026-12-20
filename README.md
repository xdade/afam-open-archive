# AFAM Open Archive 0.2.0 — experimental release

Local, experimental archive for public AFAM publications. Python 3.11+, SQLite, independently installable provider plugins. No runtime third-party dependencies. No certified preservation or legal timestamp is implied.

## Install

On macOS/Linux run `./install.sh`. On Windows create a virtual environment and install both packages with pip. Build dependencies may require internet access.

```sh
.venv/bin/afam-archive institutions
.venv/bin/afam-archive sync --institution SSAC --from 2026-08-05 --list-only
.venv/bin/afam-archive sync --institution SSAC --from 2026-08-05
.venv/bin/afam-archive verify
.venv/bin/afam-archive export --format csv --inventory publications
```

Institution directory membership does not establish that a publication section is active. Verify the official source first. Use `--archive PATH` before the command to select a private archive. `--list-only` requires an explicit start date and does not write an archive. Subsequent actual syncs overlap the last successful census by seven days and retry pending/unavailable references outside the overlap. Historical changes outside the overlap require an explicit historical sync. Failed listings do not advance the census. Nonzero exit status indicates errors, including unavailable references. `documents` counts listed references; `retried` counts additional pending references attempted. The default export remains content versions; `--inventory publications` exports the current inventory, including unavailable references.

## Guida italiana

Verificare prima la fonte istituzionale effettiva. Usare `institutions` per consultare l'anagrafica del provider e `sync --list-only` con date esplicite per verificare i risultati. Ripetere senza `--list-only` per acquisire i contenuti. `verify` controlla gli hash locali, non autenticità o completezza della fonte. Gli snapshot HTML sono risposte originali, non copie renderizzate complete. Non aprire HTML non fidato nel browser. Non pubblicare archivi o dati personali. Non eseguire sincronizzazioni concorrenti sullo stesso archivio.

## Upgrade

Stop syncs, back up the SQLite database and retain existing objects. Install both updated packages in the existing environment. Schema changes are additive. Run one explicit historical sync to establish the new census checkpoint. No historical versions are deleted.

## Development

Install with `python -m pip install -e packages/core -e packages/provider-isidata pytest ruff mypy`. Run `python -m pytest`. See docs/provider-api.md and docs/audit.md. Live tests are manual. Gazzetta is recognized by hostname but no adapter is supplied. This is experimental software; verify results against official sources.

### Quality checks

Install development tools with `python -m pip install ruff mypy pytest`.
Run `python -m ruff check packages tests`, `python -m ruff format --check packages tests`, `python -m mypy`, and `python -m pytest -q` from the repository root. CI runs quality checks and tests Python 3.11–3.14 on Linux, macOS and Windows. The matrix has not yet been executed.
