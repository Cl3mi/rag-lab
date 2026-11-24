#!/usr/bin/env bash
# Restore accounts to their starting state (deletes their workflows, credentials and vector index).
#   ./reset.sh student03            one account
#   ./reset.sh student01 tutor02    several
#   ./reset.sh --all                every account (e.g. before the next course run)
set -euo pipefail
source "$(dirname "$0")/scripts/lib.sh"
cd "$LAB_ROOT"
require_env

[[ $# -gt 0 ]] || die "Usage: ./reset.sh <account...> | --all"
for arg in "$@"; do
  [[ "$arg" == "--all" || "$arg" =~ ^(student0[1-8]|tutor0[12]|ragcheck)$ ]] \
    || die "Unknown account '$arg' (use student01-08, tutor01-02, ragcheck or --all)"
done
read -r -p "This deletes all work in: $* . Continue? [y/N] " answer
[[ "${answer,,}" =~ ^(y|yes|j|ja)$ ]] || { echo "Aborted."; exit 1; }
lab reset "$@"
