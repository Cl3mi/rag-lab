#!/usr/bin/env bash
# Runs every test suite. Needs no .env file.
set -euo pipefail
cd "$(dirname "$0")"

echo "== provisioner =="
docker build -q -t rag-lab-provisioner-test provisioner >/dev/null
docker run --rm -v "$PWD/workflows:/workflows:ro" rag-lab-provisioner-test pytest -q

echo "== labcheck =="
docker build -q -t labcheck-test labcheck >/dev/null
docker run --rm labcheck-test pytest -q

echo "== shell syntax =="
for f in ./*.sh scripts/*.sh; do bash -n "$f" && echo "ok $f"; done
if command -v shellcheck >/dev/null; then
  shellcheck -x ./*.sh scripts/*.sh || echo "shellcheck reported warnings (not fatal)"
else
  echo "shellcheck not installed (skipped)"
fi

echo "== host scripts =="
if [ -d tests ]; then
  python3 -m pytest -q tests
else
  echo "skipped (no tests/ directory yet)"
fi
