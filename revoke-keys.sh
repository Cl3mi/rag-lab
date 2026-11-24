#!/usr/bin/env bash
# After the lecture: delete every student LiteLLM key. ./setup.sh creates new ones.
set -euo pipefail
source "$(dirname "$0")/scripts/lib.sh"
cd "$LAB_ROOT"
require_env
read -r -p "Revoke all student API keys? Students lose model access immediately. [y/N] " answer
[[ "${answer,,}" =~ ^(y|yes|j|ja)$ ]] || { echo "Aborted."; exit 1; }
lab revoke-keys
