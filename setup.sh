#!/usr/bin/env bash
# One command to bring the lab up (idempotent - safe to run again at any time).
#   ./setup.sh            use LAB_MODE from .env (default gpu)
#   ./setup.sh --dev      local testing without uni key (mock chat model, CPU only)
#   ./setup.sh --cpu      laptop fallback without GPUs
set -euo pipefail
source "$(dirname "$0")/scripts/lib.sh"
cd "$LAB_ROOT"

command -v docker >/dev/null || die "Docker is not installed."
docker compose version >/dev/null 2>&1 || die "Docker Compose v2 is missing (docker compose ...)."

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env from .env.example."
fi
case "${1:-}" in
  --dev) set_env_value LAB_MODE dev ;;
  --cpu) set_env_value LAB_MODE cpu ;;
  "") ;;
  *) die "Unknown option $1 (use --dev or --cpu)" ;;
esac
MODE="$(lab_env LAB_MODE)"; MODE="${MODE:-gpu}"

# Fill empty secrets once. Hex only, so they are safe inside URLs.
[[ -n "$(lab_env N8N_ENCRYPTION_KEY)" ]] || set_env_value N8N_ENCRYPTION_KEY "$(openssl rand -hex 24)"
[[ -n "$(lab_env POSTGRES_PASSWORD)" ]] || set_env_value POSTGRES_PASSWORD "$(openssl rand -hex 16)"
[[ -n "$(lab_env LITELLM_MASTER_KEY)" ]] || set_env_value LITELLM_MASTER_KEY "sk-$(openssl rand -hex 24)"
[[ -n "$(lab_env QDRANT_API_KEY)" ]] || set_env_value QDRANT_API_KEY "$(openssl rand -hex 24)"
[[ -n "$(lab_env LAB_OWNER_PASSWORD)" ]] || set_env_value LAB_OWNER_PASSWORD "Lab-$(openssl rand -hex 6)-7"

if [[ -z "$(lab_env LAB_HOST)" ]]; then
  first_ip="$(candidate_ips | awk 'NR==1 { print $2 }')"
  set_env_value LAB_HOST "${first_ip:-localhost}"
  echo "LAB_HOST set to ${first_ip:-localhost} (change later with ./show-access.sh --apply)."
fi

if [[ "$MODE" == "gpu" ]]; then
  [[ -n "$(lab_env UNI_API_BASE)" && -n "$(lab_env UNI_API_KEY)" ]] \
    || die "Set UNI_API_BASE and UNI_API_KEY in .env (or run ./setup.sh --dev to test without them)."
  grep -q "REPLACE-WITH-UNI-MODEL-ID" litellm/config.yaml \
    && die "Put the university model IDs into litellm/config.yaml (search for REPLACE-WITH-UNI-MODEL-ID)."
  docker run --rm --gpus all "ollama/ollama:$(lab_env OLLAMA_VERSION)" nvidia-smi -L >/dev/null 2>&1 \
    || die "Docker cannot see the GPUs. Check the NVIDIA Container Toolkit (nvidia-ctk runtime configure)."
fi

mkdir -p state lab/docs lab/docs-later

section "Starting containers (mode: $MODE)"
compose build
compose up -d

section "Downloading embedding models"
for _ in $(seq 1 30); do compose exec -T ollama ollama list >/dev/null 2>&1 && break; sleep 2; done
IFS=',' read -ra models <<< "$(lab_env LAB_OLLAMA_MODELS)"
for model in "${models[@]}"; do compose exec -T ollama ollama pull "$model"; done

section "Waiting for n8n"
for _ in $(seq 1 90); do
  compose exec -T n8n node -e "fetch('http://localhost:5678/healthz/readiness').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))" \
    && break
  sleep 2
done

section "Provisioning accounts"
if ! lab setup; then
  lab handouts || true
  echo "Some accounts failed - see the !! lines above, fix the cause, then run ./setup.sh again"
  exit 1
fi
lab handouts

section "Done"
echo "Instructor login:  $(lab_env LAB_OWNER_EMAIL) / $(lab_env LAB_OWNER_PASSWORD)"
echo "Access cards:      state/handouts.html (open in a browser, print)"
echo "Next:              ./check.sh   then   ./show-access.sh"
