#!/usr/bin/env bash
# One command from a fresh clone to a tested lab on the tower. Safe to run again at any time.
#   ./install-tower.sh                  find .env (here, or on a USB stick), check the machine, ./setup.sh, ./tower-test.sh
#   ./install-tower.sh /path/to/.env    use this .env file
#   ./install-tower.sh --stress         also run the 8-student stress test (resets student01-08 afterwards)
#   ./install-tower.sh --check-only     only check the machine and the .env; change nothing
#   ./install-tower.sh --no-test        install, but skip ./tower-test.sh
# Everything is logged to state/install-<time>.log. Exit code 0 = installed and tested.
set -uo pipefail
source "$(dirname "$0")/scripts/lib.sh"
cd "$LAB_ROOT"

STRESS="" CHECK_ONLY="" NO_TEST="" ENV_SRC=""
for arg in "$@"; do
  case "$arg" in
    --stress) STRESS=--stress ;;
    --check-only) CHECK_ONLY=1 ;;
    --no-test) NO_TEST=1 ;;
    -*) die "Unknown option $arg (see the header of this script)" ;;
    *) ENV_SRC="$arg" ;;
  esac
done

mkdir -p state
LOG="$LAB_ROOT/state/install-$(date +%Y%m%d-%H%M%S).log"
exec > >(tee -a "$LOG") 2>&1
echo "Tower install $(date '+%F %T'), log: $LOG"

stop() { printf '\n%sSTOPPED:%s %s\n' "$C_RED" "$C_RESET" "$1" >&2; [[ -n "${2:-}" ]] && printf '  %s\n' "$2" >&2; exit 1; }

# ---- 1. The machine -------------------------------------------------------------------------------------
section "1/5 Machine"
for tool in git docker openssl curl awk; do
  command -v "$tool" >/dev/null && pass "$tool found" || fail "$tool is missing" "install it (e.g. sudo apt install $tool)"
done
if command -v docker >/dev/null; then
  docker compose version >/dev/null 2>&1 && pass "docker compose v2" || fail "Docker Compose v2 is missing" "install the docker-compose-plugin package"
  docker info >/dev/null 2>&1 && pass "docker daemon reachable" \
    || fail "cannot talk to the docker daemon" "start it (sudo systemctl start docker) and add yourself to the docker group: sudo usermod -aG docker \$USER, then log in again"
fi
if command -v nvidia-smi >/dev/null && nvidia-smi -L >/dev/null 2>&1; then
  gpus="$(nvidia-smi -L | wc -l)"
  if [[ "$gpus" -ge 2 ]]; then pass "$gpus GPUs visible"; else fail "only $gpus GPU visible" "docker-compose.yml puts ollama on GPU 0 and docling on GPU 1"; fi
  nvidia-smi -L | sed 's/^/      /'
else
  fail "nvidia-smi does not work" "install the NVIDIA driver and reboot"
fi
free_gb="$(df -BG --output=avail "$LAB_ROOT" | tail -n1 | tr -dc '0-9')"
[[ "${free_gb:-0}" -ge 40 ]] && pass "${free_gb} GB free on this disk" || warn "only ${free_gb:-?} GB free" "images and models need about 40 GB"
for port in 80 443; do
  if ss -ltn 2>/dev/null | awk '{print $4}' | grep -qE "[:.]$port\$"; then
    # Our own caddy already holding the port is fine (re-run); anything else is not.
    if docker ps --format '{{.Names}} {{.Ports}}' 2>/dev/null | grep -E '^rag-lab-caddy' | grep -qE ":$port->"; then
      pass "port $port is held by the lab's own caddy"
    else
      fail "port $port is already in use by another program" "stop it (ss -ltnp | grep :$port), caddy needs it"
    fi
  else
    pass "port $port is free"
  fi
done
curl -fsS -m 10 -o /dev/null https://registry-1.docker.io/v2/ -w '' 2>/dev/null; rc=$?
# 401 from the registry means reachable (curl -f turns it into rc 22); only connection errors matter.
[[ $rc -eq 0 || $rc -eq 22 ]] && pass "internet reachable (docker registry)" || fail "cannot reach the docker registry" "images and models are downloaded: check the network or proxy"
if [[ $REPORT_FAIL -eq 0 ]] && docker info >/dev/null 2>&1; then
  # On a fresh clone there is no .env yet, so take the pinned version from .env.example.
  ollama_ver="$(lab_env OLLAMA_VERSION)"
  [[ -n "$ollama_ver" ]] || ollama_ver="$(grep -E '^OLLAMA_VERSION=' .env.example | cut -d= -f2)"
  if gpu_out="$(docker run --rm --gpus all --entrypoint nvidia-smi "ollama/ollama:$ollama_ver" -L 2>&1)"; then
    pass "docker containers can use the GPUs"
  else
    echo "$gpu_out" | sed 's/^/      /'
    fail "docker cannot use the GPUs" "install nvidia-container-toolkit, then: sudo nvidia-ctk runtime configure --runtime=docker && sudo systemctl restart docker"
  fi
fi
[[ $REPORT_FAIL -eq 0 ]] || stop "the machine is not ready (see FAIL lines above)" "fix them and run ./install-tower.sh again"

# ---- 2. The .env ----------------------------------------------------------------------------------------
section "2/5 .env"
find_env_on_usb() {
  local d f
  for d in "/media/$USER"/* "/run/media/$USER"/* /media/* /mnt/* "$HOME" "$HOME/Downloads" "$HOME/Desktop"; do
    for f in "$d/.env" "$d/rag-lab.env" "$d/env"; do
      [[ -f "$f" ]] && grep -q '^UNI_API_KEY=' "$f" 2>/dev/null && { echo "$f"; return 0; }
    done
  done
  return 1
}
if [[ -z "$ENV_SRC" && ! -f .env ]]; then
  ENV_SRC="$(find_env_on_usb || true)"
  [[ -n "$ENV_SRC" ]] && echo "Found an .env at $ENV_SRC"
fi
if [[ -n "$ENV_SRC" ]]; then
  [[ -f "$ENV_SRC" ]] || stop "$ENV_SRC does not exist"
  if [[ -f .env ]] && ! cmp -s "$ENV_SRC" .env; then
    old_key="$(lab_env N8N_ENCRYPTION_KEY)"
    new_key="$(grep -E '^N8N_ENCRYPTION_KEY=' "$ENV_SRC" | tail -n1 | cut -d= -f2- | tr -d '\r')"
    if [[ -n "$old_key" && "$old_key" != "$new_key" ]] && docker volume inspect rag-lab_postgres-data >/dev/null 2>&1; then
      stop "the installed lab already uses a different N8N_ENCRYPTION_KEY than $ENV_SRC" \
           "a different key cannot read the existing data. Keep the current .env, or wipe the lab first: docker compose down -v"
    fi
    cp .env ".env.bak-$(date +%H%M%S)" && echo "Existing .env saved as .env.bak-*"
  fi
  cp "$ENV_SRC" .env && echo "Using $ENV_SRC"
fi
[[ -f .env ]] || stop "no .env found" "put it in $LAB_ROOT, or plug in the USB stick, or run: ./install-tower.sh /path/to/.env"
sed -i 's/\r$//' .env          # a stick edited on Windows has CRLF line endings
chmod 600 .env

mode="$(lab_env LAB_MODE)"
case "${mode:-gpu}" in
  gpu) pass "LAB_MODE=gpu" ;;
  *) fail "LAB_MODE=$mode" "the tower must run in gpu mode: set LAB_MODE=gpu in .env (or delete the line)" ;;
esac
for key in UNI_API_BASE UNI_API_KEY UNI_CLIENT_ID; do
  [[ -n "$(lab_env "$key")" ]] && pass "$key is set" || fail "$key is empty" "set it in .env"
done
if [[ -n "$(lab_env PUBLIC_HOST)" ]]; then
  for key in TUNNEL_TOKEN BASIC_AUTH_USER BASIC_AUTH_HASH; do
    [[ -n "$(lab_env "$key")" ]] && pass "$key is set (PUBLIC_HOST=$(lab_env PUBLIC_HOST))" || fail "$key is empty" "PUBLIC_HOST is set, so the tunnel needs it; or blank PUBLIC_HOST for LAN-only"
  done
else
  info "PUBLIC_HOST blank: LAN only, no Cloudflare tunnel"
fi
[[ $REPORT_FAIL -eq 0 ]] || stop ".env is incomplete (see FAIL lines above)" "fix .env, then run ./install-tower.sh again"

if [[ -n "$CHECK_ONLY" ]]; then
  report_summary
  echo "Check only: nothing was installed. Run ./install-tower.sh without --check-only to install."
  exit 0
fi

# ---- 3. Install -----------------------------------------------------------------------------------------
section "3/5 Install (./setup.sh)"
OLD_QDRANT=""
docker volume inspect rag-lab_qdrant-data >/dev/null 2>&1 && OLD_QDRANT=1
# Image pulls and model downloads fail now and then; setup.sh is idempotent, so retrying is safe.
ok=""
for attempt in 1 2 3; do
  echo "setup attempt $attempt of 3"
  if ./setup.sh; then ok=1; break; fi
  echo "setup attempt $attempt failed"; sleep 10
done
[[ -n "$ok" ]] || stop "./setup.sh failed three times" "read the last lines above (!! or ERROR), fix the cause, run ./install-tower.sh again. Log: $LOG"

# ---- 4. Old accounts ------------------------------------------------------------------------------------
section "4/5 Accounts from an earlier version"
if [[ -n "$OLD_QDRANT" ]]; then
  echo "An older (Qdrant) install was found: its accounts have no pgvector schema, so they are reset once."
  yes y | ./reset.sh --all || stop "reset --all failed" "run it by hand: ./reset.sh --all"
else
  info "none (fresh install or already on pgvector)"
fi

# ---- 5. Test --------------------------------------------------------------------------------------------
section "5/5 Test"
if [[ -n "$NO_TEST" ]]; then
  echo "Skipped (--no-test). Run ./tower-test.sh --stress when you are ready."
  exit 0
fi
./tower-test.sh $STRESS
rc=$?
echo
if [[ $rc -eq 0 ]]; then
  echo "${C_GREEN}${C_BOLD}READY.${C_RESET} Access cards: state/handouts.html   Addresses: ./show-access.sh"
else
  echo "${C_RED}${C_BOLD}NOT READY.${C_RESET} Send me the newest state/tower-test-*.log and $LOG"
fi
exit $rc
