#!/usr/bin/env bash
# Regenerate the printable access cards (state/handouts.html), e.g. after LAB_HOST changed.
set -euo pipefail
source "$(dirname "$0")/scripts/lib.sh"
cd "$LAB_ROOT"
require_env
lab handouts
