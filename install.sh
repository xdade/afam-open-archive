#!/bin/sh
set -eu
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/python -m pip install ./packages/core ./packages/provider-isidata
printf '\nRun: %s/.venv/bin/afam-archive --help\n' "$PWD"
