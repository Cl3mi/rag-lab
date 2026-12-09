#!/usr/bin/env bash
# Full hardware test for the tower. Run it the day before the lecture, after ./setup.sh.
#   ./tower-test.sh             preflight, services, 06, load, RAG regression, GPU/model report
#   ./tower-test.sh --stress    additionally 8 students at once (index, evaluate, 06). Slow, and it RESETS
#                               student01-08 at the end, so never run it while students are working.
# Everything is also written to state/tower-test-<time>.log. Exit code 0 = ready for the lecture.
set -uo pipefail
source "$(dirname "$0")/scripts/lib.sh"
cd "$LAB_ROOT"
require_env
STRESS=""
case "${1:-}" in
  --stress) STRESS=1 ;;
  "") ;;
  *) die "Unknown option $1 (use --stress)" ;;
esac

LOG="$LAB_ROOT/state/tower-test-$(date +%Y%m%d-%H%M%S).log"
exec > >(tee -a "$LOG") 2>&1
echo "Tower test $(date '+%F %T'), log: $LOG"

MODE="$(lab_env LAB_MODE)"; MODE="${MODE:-gpu}"
STAGES=()
stage() {  # stage <name> <command...>: runs it, records PASS/FAIL, never stops the others
  local name="$1"; shift
  section "$name"
  if "$@"; then STAGES+=("PASS  $name"); else STAGES+=("FAIL  $name"); fi
}

section "Preflight"
# The check code runs from the baked provisioner image; rebuild it so a fresh git pull is always what gets tested.
compose build provisioner >/dev/null 2>&1 && pass "provisioner image is current" || fail "could not build the provisioner image" "run ./setup.sh"
if [[ "$MODE" == "gpu" ]]; then pass "LAB_MODE=gpu"; else fail "LAB_MODE=$MODE" "this test is for the tower hardware: set LAB_MODE=gpu (./setup.sh)"; fi
if command -v nvidia-smi >/dev/null; then
  gpus="$(nvidia-smi -L | wc -l)"
  if [[ "$gpus" -ge 2 ]]; then pass "$gpus GPUs visible to the host"; else pass "$gpus GPU visible" "ollama and docling share it (DOCLING_GPU=$(lab_env DOCLING_GPU) in .env)"; fi
  nvidia-smi --query-gpu=index,name,memory.used,memory.total --format=csv,noheader | sed 's/^/      /'
else
  fail "nvidia-smi not found" "install the NVIDIA driver"
fi
for model in bge-m3 nomic-embed-text; do
  if compose exec -T ollama ollama list 2>/dev/null | grep -q "^$model"; then pass "ollama has $model"; else fail "ollama is missing $model" "run ./setup.sh"; fi
done
# The local chat model is optional: the lab's chat runs on the remote uni API.
if compose exec -T ollama ollama list 2>/dev/null | grep -q "^qwen2.5:3b"; then pass "ollama has qwen2.5:3b"; else warn "ollama is missing qwen2.5:3b" "only workflow 06 (local model) needs it; run ./setup.sh"; fi
[[ $REPORT_FAIL -eq 0 ]] && STAGES+=("PASS  Preflight") || STAGES+=("FAIL  Preflight")

stage "Services, GPUs, accounts   (./check.sh)" ./check.sh
# The local model is a bonus on a one-GPU tower: a failure here is a warning, the remote uni API carries the lab.
section "Workflow 06 + local model  (./check.sh --share)"
if ./check.sh --share; then STAGES+=("PASS  Workflow 06 + local model (./check.sh --share)")
else STAGES+=("WARN  Workflow 06 + local model (optional on one GPU): see above"); fi
stage "10 parallel requests       (./check.sh --load)" ./check.sh --load
stage "RAG regression             (./check.sh --rag)" ./check.sh --rag

if [[ -n "$STRESS" ]]; then
  SAMPLES="$(mktemp)"
  nvidia-smi --query-gpu=index,memory.used,utilization.gpu --format=csv,noheader,nounits -l 5 > "$SAMPLES" 2>/dev/null &
  SAMPLER=$!
  stage "Stress: 8 students at once (./check.sh --stress)" ./check.sh --stress
  kill "$SAMPLER" 2>/dev/null; wait "$SAMPLER" 2>/dev/null
  section "GPU peaks during the stress test"
  awk -F', *' '{ if ($2 > m[$1]) m[$1] = $2; if ($3 > u[$1]) u[$1] = $3 }
               END { for (i in m) printf "      GPU %s: peak %d MiB, peak utilisation %d %%\n", i, m[i], u[i] }' "$SAMPLES" | sort
  rm -f "$SAMPLES"
fi

section "Models resident in GPU memory (ollama ps)"
compose exec -T ollama ollama ps | sed 's/^/      /'
loaded="$(compose exec -T ollama ollama ps | grep -c -E "bge-m3|nomic-embed-text|qwen2.5")"
if [[ "$loaded" -ge 3 ]]; then pass "bge-m3, nomic and qwen2.5:3b are all resident"; else warn "only $loaded of the 3 models are resident" "an evicted model reloads on the next request; on one GPU shared with docling this is expected under load"; fi

section "Result"
printf '%s\n' "${STAGES[@]}"
failed="$(printf '%s\n' "${STAGES[@]}" | grep -c '^FAIL')"
if [[ "$failed" -eq 0 ]]; then
  echo "${C_BOLD}Tower test passed${STRESS:+ (including the stress test)}.${C_RESET} Log: $LOG"
  [[ -n "$STRESS" ]] || echo "The stress test was not run (./tower-test.sh --stress)."
  exit 0
fi
echo "${C_BOLD}$failed stage(s) failed.${C_RESET} Details above and in $LOG"
exit 1
