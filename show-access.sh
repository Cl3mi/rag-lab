#!/usr/bin/env bash
# Show how students reach the lab: URL + big QR code (+ state/access.png for slides).
#   ./show-access.sh                     show current address
#   ./show-access.sh --ip 192.168.50.10  pick a specific interface address
#   ./show-access.sh --apply             also make n8n use this address (after the IP changed)
#   ./show-access.sh --mdns              also announce http://rag-lab.local (sudo)
set -euo pipefail
source "$(dirname "$0")/scripts/lib.sh"
cd "$LAB_ROOT"
require_env

chosen="" apply=0 mdns=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --ip) chosen="$2"; shift 2 ;;
    --apply) apply=1; shift ;;
    --mdns) mdns=1; shift ;;
    *) die "Unknown option $1" ;;
  esac
done

current="$(lab_env LAB_HOST)"
mapfile -t candidates < <(candidate_ips)
[[ ${#candidates[@]} -gt 0 ]] || die "No usable network address found. Is a network cable / WiFi connected?"

section "Network addresses of this machine"
for entry in "${candidates[@]}"; do
  marker=""; [[ "${entry#* }" == "$current" ]] && marker="  <- LAB_HOST"
  info "$entry$marker"
done

if [[ -z "$chosen" ]]; then
  for entry in "${candidates[@]}"; do [[ "${entry#* }" == "$current" ]] && chosen="$current"; done
fi
if [[ -z "$chosen" ]]; then
  [[ ${#candidates[@]} -eq 1 ]] || die "Several addresses - choose one with --ip <address> (and --apply)."
  chosen="${candidates[0]#* }"
fi

if [[ "$chosen" != "$current" ]]; then
  if [[ $apply -eq 1 ]]; then
    set_env_value LAB_HOST "$chosen"
    compose up -d n8n
    lab handouts
    pass "LAB_HOST changed from '${current}' to '$chosen'; n8n restarted, handouts regenerated"
  else
    warn "LAB_HOST in .env is '$current' but you selected $chosen" "Run again with --apply, otherwise chat links inside n8n point to the old address."
  fi
fi

if [[ $mdns -eq 1 ]]; then
  command -v avahi-publish >/dev/null || die "avahi-publish missing: sudo apt install avahi-utils"
  sudo systemctl stop rag-lab-mdns 2>/dev/null || true
  sudo systemd-run --unit rag-lab-mdns --collect avahi-publish -a -R rag-lab.local "$chosen" >/dev/null
  pass "Announcing http://rag-lab.local -> $chosen (stop: sudo systemctl stop rag-lab-mdns)"
fi

section "Students open"
lab access --url "http://$chosen/" --png /state/access.png
info "QR code for slides: state/access.png"
info "Network test page:  http://$chosen/lab-check"
