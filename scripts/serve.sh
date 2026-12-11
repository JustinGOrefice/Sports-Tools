#!/usr/bin/env bash
# Build the web app and start the service that serves it, on this computer only.
#
#   scripts/serve.sh              # then open http://127.0.0.1:8000
#   scripts/serve.sh --port 9000  # takes every option of `sports-tools serve`
#
# It needs uv and Node.js (see README.md). The web app's packages are installed on the
# first run, and again whenever web/package-lock.json changes.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
command -v uv >/dev/null || { echo "error: uv is not installed" >&2; exit 1; }
command -v npm >/dev/null || { echo "error: Node.js (with npm) is not installed" >&2; exit 1; }

if [[ ! -f web/node_modules/.package-lock.json ||
      web/package-lock.json -nt web/node_modules/.package-lock.json ]]; then
  npm --prefix web ci
fi
npm --prefix web run build

exec uv run sports-tools serve "$@"
