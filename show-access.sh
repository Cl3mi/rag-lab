#!/usr/bin/env bash
# Show how students reach the lab: URL + big QR code (+ state/access.png for slides).
#   ./show-access.sh                     show current address
#   ./show-access.sh --ip 192.168.50.10  pick a specific interface address
#   ./show-access.sh --apply             also make n8n use this address (after the IP changed)
#   --force                              allow --apply with an address not on this machine
#   ./show-access.sh --mdns              also announce http://rag-lab.local (sudo)
set -euo pipefail
source "$(dirname "$0")/scripts/lib.sh"
cd "$LAB_ROOT"
require_env

chosen="" apply=0 mdns=0 force=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --ip) [[ $# -ge 2 && -n "$2" ]] || die "Usage: --ip <address>"; chosen="$2"; shift 2 ;;
    --apply) apply=1; shift ;;
    --mdns) mdns=1; shift ;;
    --force) force=1; shift ;;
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

if [[ -z "$chosen" && ${#candidates[@]} -gt 1 ]]; then
  warn "Several network addresses - make sure LAB_HOST is the one on the student network (use --ip <address> --apply)"
fi

# A hostname LAB_HOST is kept as it is unless --ip is given.
if [[ -z "$chosen" && -n "$current" && ! "$current" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  chosen="$current"
fi
if [[ -z "$chosen" ]]; then
  for entry in "${candidates[@]}"; do [[ "${entry#* }" == "$current" ]] && chosen="$current"; done
fi
if [[ -z "$chosen" ]]; then
  [[ ${#candidates[@]} -eq 1 ]] || die "Several addresses - choose one with --ip <address> (and --apply)."
  chosen="${candidates[0]#* }"
fi

known=0
for entry in "${candidates[@]}"; do [[ "${entry#* }" == "$chosen" ]] && known=1; done
if [[ $known -eq 0 && "$chosen" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  warn "$chosen is not an address of this machine"
  [[ $apply -eq 0 || $force -eq 1 ]] || die "Refusing --apply with an unknown address (add --force to override)."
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
  sleep 1
  systemctl is-active --quiet rag-lab-mdns || die "avahi-publish exited - is avahi-daemon running?"
  pass "Announcing http://rag-lab.local -> $chosen (stop: sudo systemctl stop rag-lab-mdns)"
fi

public_host="$(lab_env PUBLIC_HOST)"
section "Students open"
if [[ -n "$public_host" ]]; then
  lab access --url "https://$public_host/" --png /state/access.png
  info "QR code for slides: state/access.png"
  info "Behind Cloudflare basic auth - username: $(lab_env BASIC_AUTH_USER)  (password: the one you hashed into BASIC_AUTH_HASH)"
else
  lab access --url "http://$chosen/" --png /state/access.png
  info "QR code for slides: state/access.png"
  info "Network test page:  http://$chosen/lab-check"
fi
