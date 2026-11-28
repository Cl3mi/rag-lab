#!/usr/bin/env bash
# Shared helpers for the lab scripts. Source it; don't run it.

LAB_ROOT="${LAB_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"

if [[ -t 1 && -z "${NO_COLOR:-}" ]]; then
  C_GREEN=$'\e[32m' C_RED=$'\e[31m' C_YELLOW=$'\e[33m' C_BOLD=$'\e[1m' C_RESET=$'\e[0m'
else
  C_GREEN="" C_RED="" C_YELLOW="" C_BOLD="" C_RESET=""
fi

REPORT_PASS=0 REPORT_WARN=0 REPORT_FAIL=0

section() { printf '\n%s== %s%s\n' "$C_BOLD" "$1" "$C_RESET"; }
info()    { printf '      %s\n' "$*"; }
pass()    { REPORT_PASS=$((REPORT_PASS + 1)); printf '%sPASS%s  %s\n' "$C_GREEN" "$C_RESET" "$1"; [[ -n "${2:-}" ]] && info "$2"; return 0; }
warn()    { REPORT_WARN=$((REPORT_WARN + 1)); printf '%sWARN%s  %s\n' "$C_YELLOW" "$C_RESET" "$1"; [[ -n "${2:-}" ]] && info "$2"; return 0; }
fail()    { REPORT_FAIL=$((REPORT_FAIL + 1)); printf '%sFAIL%s  %s\n' "$C_RED" "$C_RESET" "$1"; [[ -n "${2:-}" ]] && info "$2"; return 0; }
die()     { printf '%sERROR%s %s\n' "$C_RED" "$C_RESET" "$*" >&2; exit 1; }

report_summary() {
  printf '\n%s%d failed, %d warnings, %d passed%s\n' "$C_BOLD" "$REPORT_FAIL" "$REPORT_WARN" "$REPORT_PASS" "$C_RESET"
  [[ $REPORT_FAIL -eq 0 ]]
}

# Value of KEY in .env (empty if missing).
lab_env() {
  [[ -f "$LAB_ROOT/.env" ]] || return 0
  local value
  value="$(grep -E "^$1=" "$LAB_ROOT/.env" | tail -n1 | cut -d= -f2- | tr -d '\r')" || true
  if [[ "$value" =~ ^\"(.*)\"$ || "$value" =~ ^\'(.*)\'$ ]]; then value="${BASH_REMATCH[1]}"; fi
  printf '%s\n' "$value"
  return 0
}

# Replace or append KEY=VALUE in .env.
set_env_value() {
  local key="$1" value="$2" file="$LAB_ROOT/.env" escaped
  # Make sure the last line is terminated before appending.
  if [[ -s "$file" && -n "$(tail -c1 "$file")" ]]; then printf '\n' >> "$file"; fi
  escaped="$(printf '%s' "$value" | sed -e 's/[\\|&]/\\&/g')"
  if grep -qE "^$key=" "$file" 2>/dev/null; then
    sed -i "s|^$key=.*|$key=$escaped|" "$file"
  else
    printf '%s=%s\n' "$key" "$value" >> "$file"
  fi
}

# docker compose with the override files for LAB_MODE (gpu | cpu | dev).
compose() {
  local mode files=(-f "$LAB_ROOT/docker-compose.yml")
  mode="$(lab_env LAB_MODE)"
  case "${mode:-gpu}" in
    gpu) ;;
    cpu) files+=(-f "$LAB_ROOT/compose.cpu.yml") ;;
    dev) files+=(-f "$LAB_ROOT/compose.cpu.yml" -f "$LAB_ROOT/compose.dev.yml") ;;
    poc) files+=(-f "$LAB_ROOT/compose.cpu.yml" -f "$LAB_ROOT/compose.poc.yml") ;;
    *) die "Unknown LAB_MODE '$mode' in .env (use gpu, cpu, dev or poc)" ;;
  esac
  # Opt-in public-access overlay (Cloudflare tunnel + Caddy basic auth), independent of LAB_MODE.
  [[ -n "$(lab_env PUBLIC_HOST)" ]] && files+=(-f "$LAB_ROOT/compose.tunnel.yml")
  docker compose --project-directory "$LAB_ROOT" "${files[@]}" "$@"
}

# Abort early when .env is missing (the provisioner service needs it).
require_env() { [[ -f "$LAB_ROOT/.env" ]] || die "No .env - run ./setup.sh first"; }

# Run the provisioner CLI: lab <command> [args]
# Runs as the owner of state/ (not the caller: under sudo that would be root);  HOME=/tmp because that uid has no home in the image.
lab() { compose run --rm --user "$(stat -c %u:%g "$LAB_ROOT/state")" -e HOME=/tmp provisioner python -m lab "$@"; }

# wait_for <name> <cmd...>: retry until cmd succeeds (WAIT_TRIES x WAIT_SLEEP s, default 90 x 2s), else die.
wait_for() {
  local name="$1" i; shift
  for ((i = 0; i < ${WAIT_TRIES:-90}; i++)); do
    "$@" >/dev/null 2>&1 && return 0
    sleep "${WAIT_SLEEP:-2}"
  done
  die "$name did not become ready - check: docker compose logs $name"
}

# True when the compose service's container reports healthy.
docling_healthy() {
  [[ "$(docker inspect -f '{{.State.Health.Status}}' "$(compose ps -q docling)" 2>/dev/null)" == "healthy" ]]
}

# "<interface> <ipv4>" pairs that students could reach, skipping loopback and Docker bridges.
candidate_ips() {
  ip -4 -o addr show scope global 2>/dev/null \
    | awk '{ split($4, a, "/"); print $2, a[1] }' \
    | grep -vE '^(lo|docker[0-9]*|br-[^ ]+|veth[^ ]*|virbr[0-9]*) ' || true
}
