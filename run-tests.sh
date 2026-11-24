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

echo "== host scripts =="
if [ -d tests ]; then
  python3 -m pytest -q tests
else
  echo "skipped (no tests/ directory yet)"
fi
