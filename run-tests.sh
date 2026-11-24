#!/usr/bin/env bash
# Runs every test suite. Needs no .env file.
set -euo pipefail
shopt -s nullglob
cd "$(dirname "$0")"

echo "== provisioner =="
docker build -q -t rag-lab-provisioner-test provisioner >/dev/null
docker run --rm -v "$PWD/workflows:/workflows:ro" rag-lab-provisioner-test pytest -q

echo "== labcheck =="
docker build -q -t labcheck-test labcheck >/dev/null
docker run --rm labcheck-test pytest -q

echo "== corpus =="
docker build -q -t rag-lab-corpus corpus/build >/dev/null
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q

echo "== shell syntax =="
for f in ./*.sh scripts/*.sh corpus/*.sh; do bash -n "$f" && echo "ok $f"; done
if command -v shellcheck >/dev/null; then
  shellcheck -x ./*.sh scripts/*.sh corpus/*.sh || echo "shellcheck reported warnings (not fatal)"
else
  echo "shellcheck not installed (skipped)"
fi

echo "== host scripts =="
python3 -m pytest -q tests
