#!/usr/bin/env bash
# Smoke test of the whole lab. Exit code 0 = ready for the lecture.
#   ./check.sh          services, models, all 10 accounts
#   ./check.sh --load   additionally 10 parallel embed+chat runs
set -uo pipefail
source "$(dirname "$0")/scripts/lib.sh"
cd "$LAB_ROOT"
require_env
MODE="$(lab_env LAB_MODE)"; MODE="${MODE:-gpu}"

section "Containers"
for svc in caddy postgres n8n litellm ollama qdrant docling labcheck; do
  state="$(compose ps --format '{{.State}}' "$svc" 2>/dev/null)"
  [[ "$state" == "running" ]] && pass "$svc running" || fail "$svc not running" "state: ${state:-missing}. Try: ./setup.sh"
done

section "GPUs"
if [[ "$MODE" == "gpu" ]]; then
  for svc in ollama docling; do
    gpu="$(compose exec -T "$svc" nvidia-smi -L 2>/dev/null | head -n1)"
    [[ -n "$gpu" ]] && pass "$svc sees $gpu" || fail "$svc sees no GPU" "Check NVIDIA Container Toolkit and device_ids in docker-compose.yml"
  done
  # Docling only uses the GPU if its PyTorch build supports the card (RTX 2080 = compute capability 7.5).
  if compose exec -T docling python -c "import torch,sys; sys.exit(0 if torch.cuda.is_available() else 1)" >/dev/null 2>&1; then
    pass "docling: PyTorch can use CUDA"
  else
    warn "docling: PyTorch cannot use CUDA" "Docling runs on CPU (slower). Set DOCLING_IMAGE to the -cu130 or -cpu image in .env if needed."
  fi
else
  info "skipped (LAB_MODE=$MODE)"
fi

section "Services and accounts (from inside the lab network)"
lab check "$@" && pass "provisioner checks" || fail "provisioner checks" "see FAIL lines above"

report_summary
