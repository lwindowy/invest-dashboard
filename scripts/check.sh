#!/usr/bin/env bash
# Run offline. With arguments, also exercise an existing Pages snapshot.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD/scripts${PYTHONPATH:+:$PYTHONPATH}"
python -m unittest discover -s tests
python scripts/thesis.py check
for file in site/*.js; do node --check "$file"; done
node --test tests/*.test.js
git diff --check
git diff --cached --check
if (( $# )); then python tests/browser_smoke.py "$@"; fi
