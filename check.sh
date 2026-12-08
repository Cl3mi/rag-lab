#!/usr/bin/env bash
# Smoke test of the whole lab. Exit code 0 = ready for the lecture.
#   ./check.sh          services, models, all 10 accounts
#   ./check.sh --load   additionally 10 parallel embed+chat runs
#   ./check.sh --rag    RAG regression on the hidden ragcheck account (~1.5 min on the dev stack with
#                       the mock LLM; real LLM answers and judging add time). Runs only this check.
#   ./check.sh --stress 8 students at once: index, evaluate, ask 06. Slow; RESETS student01-08 afterwards.
#   ./check.sh --share  workflow 06 end to end (as ragcheck) + 8 parallel local-chat questions. Runs only this check.
set -uo pipefail
source "$(dirname "$0")/scripts/lib.sh"
cd "$LAB_ROOT"
require_env
MODE="$(lab_env LAB_MODE)"; MODE="${MODE:-gpu}"

section "Containers"
for svc in caddy postgres n8n litellm ollama docling labcheck; do
  state="$(compose ps --format '{{.State}}' "$svc" 2>/dev/null)"
  [[ "$state" == "running" ]] && pass "$svc running" || fail "$svc not running" "state: ${state:-missing}. Try: ./setup.sh"
done
if [[ -n "$(lab_env PUBLIC_HOST)" ]]; then   # only present when the tunnel overlay is on
  state="$(compose ps --format '{{.State}}' cloudflared 2>/dev/null)"
  [[ "$state" == "running" ]] && pass "cloudflared running" || fail "cloudflared not running" "state: ${state:-missing}. Try: ./setup.sh"
fi

section "GPUs"
if [[ "$MODE" == "gpu" ]]; then
  for svc in ollama docling; do
    gpu="$(compose exec -T "$svc" nvidia-smi -L 2>/dev/null | head -n1)"
    [[ -n "$gpu" ]] && pass "$svc sees $gpu" || fail "$svc sees no GPU" "Check NVIDIA Container Toolkit and device_ids in docker-compose.yml"
  done
  # Docling only uses the GPU if its PyTorch build supports the card (RTX 2080 = compute capability 7.5).
  # Run a real kernel: is_available() can be true for a card whose architecture the build cannot execute.
  if cuda_out="$(compose exec -T docling python -c "import torch; torch.zeros(1, device='cuda').add_(1); print(torch.cuda.get_device_name(0), torch.cuda.get_arch_list())" 2>/dev/null)"; then
    pass "docling: PyTorch runs CUDA kernels" "$(tail -n1 <<< "$cuda_out")"
  else
    warn "docling: PyTorch cannot use CUDA" "Docling runs on CPU (slower). Set DOCLING_IMAGE to the -cu130 or -cpu image in .env if needed."
  fi
else
  info "skipped (LAB_MODE=$MODE)"
fi

section "Services and accounts (from inside the lab network)"
lab check "$@" && pass "provisioner checks" || fail "provisioner checks" "see FAIL lines above"

report_summary
