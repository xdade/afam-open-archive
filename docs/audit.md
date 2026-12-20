# 0.2.0 release audit

Baseline: 0.1.2. Preserve original bytes, publication identity, content hashes and existing SQLite tables. Add census_runs to separate successful enumeration from download success. Inventory writes precede checkpoint in a transaction; pending references can be retried after interruption. A missing file remains an error. Historical content remains preserved. The seven-day overlap is unchanged.

Security: HTTPS/public DNS preflight and redirect validation, cross-host form redirect rejection, bounded responses, atomic object/report writes, hash syntax validation. DNS preflight is not connection pinning; DNS rebinding, proxies and network policy remain outside this protection. Redirects use urllib behavior; redirect pacing is not guaranteed. HTML snapshots are untrusted active content. Do not serve or render them directly. Plugins execute trusted installed Python code. No auto-installation. No legal authenticity or completeness guarantee. Single writer recommended. No full filesystem crash-durability guarantee or orphan garbage collection.

Architecture: known-provider hostname signatures moved into package data; CLI still defaults to ISIDATA for compatibility. Source discovery, HTML fingerprints, full provider conformance tests and metadata history remain future work. No new framework. Directory cache is per provider instance. Existing binary and HTML version semantics unchanged.

Privacy: source-only distribution, synthetic tests; no real archive, HTML fixtures, logs or credentials. Public documents may contain personal data. No automatic republication. Review Git staging before publishing.

Validation: synthetic tests and private local replay of 14 captured listing pages. Live upgrade and incremental retry validated locally. Ruff, mypy and nine pytest tests passed on macOS. Broader platform CI remains pending. No claim of exhaustive security audit.
