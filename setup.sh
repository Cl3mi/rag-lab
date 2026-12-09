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
chmod 600 .env
# Old volumes plus a fresh (or hand-copied) .env would mean a new encryption key that cannot read the old data.
if [[ -z "$(lab_env N8N_ENCRYPTION_KEY)" ]] && docker volume inspect rag-lab_postgres-data >/dev/null 2>&1; then
  die "Docker volumes from an earlier install exist, but .env is new. Restore the old .env, or wipe everything with: docker compose down -v"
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
[[ -n "$(lab_env LAB_OWNER_PASSWORD)" ]] || set_env_value LAB_OWNER_PASSWORD "Lab-$(openssl rand -hex 6)-7"

# An .env from an older install lists only the embedders. Workflow 06 needs the local chat model too.
models_now="$(lab_env LAB_OLLAMA_MODELS)"
if [[ -n "$models_now" && ",${models_now// /}," != *",qwen2.5:3b,"* ]]; then
  set_env_value LAB_OLLAMA_MODELS "$models_now,qwen2.5:3b"
  echo "LAB_OLLAMA_MODELS now includes qwen2.5:3b (the local chat model for workflow 06)."
fi

if [[ -z "$(lab_env LAB_HOST)" ]]; then
  first_ip="$(candidate_ips | awk 'NR==1 { print $2 }')"
  set_env_value LAB_HOST "${first_ip:-localhost}"
  echo "LAB_HOST set to ${first_ip:-localhost} (change later with ./show-access.sh --apply)."
  if [[ "$(candidate_ips | wc -l)" -gt 1 ]]; then
    echo "Several network addresses - make sure LAB_HOST is the one on the student network (use --ip <address> --apply)"
  fi
fi

# Public-access overlay (any mode): if PUBLIC_HOST is set, the tunnel + basic auth also need these.
if [[ -n "$(lab_env PUBLIC_HOST)" ]]; then
  # Backfill the pinned image tag for .env files created before the tunnel overlay existed.
  [[ -n "$(lab_env CLOUDFLARED_VERSION)" ]] || set_env_value CLOUDFLARED_VERSION 2025.8.1
  if [[ -z "$(lab_env TUNNEL_TOKEN)" || -z "$(lab_env BASIC_AUTH_USER)" || -z "$(lab_env BASIC_AUTH_HASH)" ]]; then
    echo "PUBLIC_HOST is set, so the Cloudflare tunnel overlay is on. It also needs:" >&2
    echo "  TUNNEL_TOKEN      (Cloudflare Zero Trust > Networks > Tunnels)" >&2
    echo "  BASIC_AUTH_USER   (shared class username)" >&2
    echo "  BASIC_AUTH_HASH   generate with:" >&2
    echo "    docker run --rm caddy:$(lab_env CADDY_VERSION) caddy hash-password --plaintext 'YOUR-PASSWORD'" >&2
    die "Set TUNNEL_TOKEN, BASIC_AUTH_USER and BASIC_AUTH_HASH in .env (or blank PUBLIC_HOST for LAN-only)."
  fi
  # docker compose interpolates '$' in env values, and bcrypt hashes are full of them ($2a$14$...).
  # Escape each '$' as '$$' so compose hands Caddy the real hash. Idempotent: bcrypt never has '$$'.
  hash="$(lab_env BASIC_AUTH_HASH)"
  if [[ "$hash" == *'$'* && "$hash" != *'$$'* ]]; then
    set_env_value BASIC_AUTH_HASH "${hash//\$/\$\$}"
    echo "Escaped '\$' to '\$\$' in BASIC_AUTH_HASH so docker compose passes it to Caddy intact."
  fi
fi

if [[ "$MODE" == "gpu" ]]; then
  [[ -n "$(lab_env UNI_API_BASE)" && -n "$(lab_env UNI_API_KEY)" && -n "$(lab_env UNI_CLIENT_ID)" ]] \
    || die "Set UNI_API_BASE, UNI_API_KEY and UNI_CLIENT_ID in .env (or run ./setup.sh --dev to test without them)."
  # The ollama image's entrypoint is /bin/ollama, so override it to run nvidia-smi.
  if ! gpu_out="$(docker run --rm --gpus all --entrypoint nvidia-smi "ollama/ollama:$(lab_env OLLAMA_VERSION)" -L 2>&1)"; then
    echo "$gpu_out" >&2
    die "Docker cannot see the GPUs. Check the NVIDIA Container Toolkit (nvidia-ctk runtime configure)."
  fi
  # Two GPUs: ollama on 0, docling on 1. One GPU: both share GPU 0. Explicit values in .env win.
  gpu_count="$(grep -c '^GPU ' <<< "$gpu_out")"
  [[ -n "$(lab_env OLLAMA_GPU)" ]] || set_env_value OLLAMA_GPU 0
  if [[ -z "$(lab_env DOCLING_GPU)" ]]; then
    set_env_value DOCLING_GPU "$([[ "$gpu_count" -ge 2 ]] && echo 1 || echo 0)"
    [[ "$gpu_count" -ge 2 ]] || echo "One GPU found: ollama and docling share GPU 0 (DOCLING_GPU=0)."
  fi
fi

mkdir -p state lab/docs

section "Starting containers (mode: $MODE)"
compose --profile tools build
compose up -d

section "Waiting for services"
wait_for ollama compose exec -T ollama ollama list
wait_for n8n compose exec -T n8n node -e "fetch('http://localhost:5678/healthz/readiness').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
wait_for litellm compose exec -T litellm python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:4000/health/liveliness')"
# The GPU image is large; docling reports healthy only after it started up.
WAIT_TRIES=300 wait_for docling docling_healthy

section "Downloading embedding models"
IFS=',' read -ra models <<< "$(lab_env LAB_OLLAMA_MODELS)"
for model in "${models[@]}"; do
  model="${model#"${model%%[![:space:]]*}"}"; model="${model%"${model##*[![:space:]]}"}"
  [[ -n "$model" ]] || continue
  compose exec -T ollama ollama pull "$model"
done

section "Warming the local chat model"
# Loads it into GPU memory now, so the first student's question does not wait for a cold start.
# The tag must match litellm/config.yaml (local-chat) and LAB_OLLAMA_MODELS.
if compose exec -T ollama ollama run qwen2.5:3b "ok" >/dev/null 2>&1; then
  pass "qwen2.5:3b loaded"
else
  echo "  warm-up failed - the first question will be slow"
fi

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
