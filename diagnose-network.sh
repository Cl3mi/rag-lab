#!/usr/bin/env bash
# Network diagnostics for test day. Run on the tower, then open http://<tower>/lab-check on a room PC.
set -uo pipefail
source "$(dirname "$0")/scripts/lib.sh"
cd "$LAB_ROOT"
require_env
LAB_HOST="$(lab_env LAB_HOST)"
UNI_API_BASE="$(lab_env UNI_API_BASE)"

section "Network interfaces"
mapfile -t candidates < <(candidate_ips)
if [[ ${#candidates[@]} -eq 0 ]]; then
  fail "no usable IPv4 address" "Connect LAN cable or WiFi."
else
  for entry in "${candidates[@]}"; do pass "interface ${entry% *} has ${entry#* }"; done
fi
lab_ip="$LAB_HOST"
if [[ ! "$LAB_HOST" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  lab_ip="$(getent hosts "$LAB_HOST" | awk 'NR==1 { print $1 }')"
  [[ -n "$lab_ip" ]] && info "LAB_HOST $LAB_HOST resolves to $lab_ip"
fi
host_found=0
for entry in "${candidates[@]}"; do [[ "${entry#* }" == "$lab_ip" ]] && host_found=1; done
if [[ $host_found -eq 1 ]]; then
  pass "LAB_HOST ($LAB_HOST) belongs to this machine"
else
  fail "LAB_HOST ($LAB_HOST) is not an address of this machine" "Run ./show-access.sh --ip <address> --apply"
fi

section "Internet route"
route="$(ip route get 1.1.1.1 2>/dev/null | head -n1)"
if [[ -n "$route" ]]; then
  pass "default route: $(awk '{for (i=1;i<=NF;i++) if ($i=="dev") print $(i+1)}' <<< "$route")"
else
  fail "no route to the internet" "The uni API will not work."
fi

section "Local firewall"
ufw_out="$(command -v ufw >/dev/null && sudo -n ufw status 2>/dev/null)"
if grep -q "Status: active" <<< "$ufw_out"; then
  if grep -qE '^80(/tcp)?\s+ALLOW' <<< "$ufw_out"; then
    pass "ufw active and allows port 80" "Docker-published ports are not affected by ufw anyway."
  else
    warn "ufw active, no rule for port 80" "Docker-published ports bypass ufw, so this is probably fine. The real test: open /lab-check from a room PC. If blocked: sudo ufw allow 80/tcp"
  fi
elif command -v ufw >/dev/null && ! sudo -n true 2>/dev/null; then
  warn "could not read ufw status (needs sudo)" "Check manually: sudo ufw status"
else
  pass "ufw not active"
fi
# Docker publishes port 80 through its own iptables rules (bypassing ufw INPUT rules); the room-PC /lab-check test is the real check.

section "Port 80 (Caddy)"
listen_out="$(ss -ltn 2>/dev/null | awk '{print $4}')"
if grep -qE '(^|:)80$' <<< "$listen_out"; then
  pass "something listens on port 80"
else
  fail "nothing listens on port 80" "Is the stack running? ./setup.sh"
fi
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://$LAB_HOST/lab-check/" 2>/dev/null)"
[[ "$code" == "200" ]] && pass "http://$LAB_HOST/lab-check reachable from this machine" \
  || fail "http://$LAB_HOST/lab-check returned '$code'" "Check: ./check.sh"
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://$LAB_HOST/healthz/readiness" 2>/dev/null)"
[[ "$code" == "200" ]] && pass "n8n ready behind Caddy" || fail "n8n behind Caddy returned '$code'"

section "mDNS (optional convenience)"
if systemctl is-active --quiet avahi-daemon 2>/dev/null; then
  if systemctl is-active --quiet rag-lab-mdns 2>/dev/null; then
    pass "rag-lab.local is announced" "May still be blocked on campus networks - the IP always works."
  else
    warn "avahi running, rag-lab.local not announced" "./show-access.sh --mdns"
  fi
else
  warn "avahi-daemon not running" "Students must use the IP address (fine)."
fi

section "University API"
if [[ -z "$UNI_API_BASE" ]]; then
  warn "UNI_API_BASE not set" "Expected in dev mode only."
else
  host="$(sed -E 's#^https?://([^/:]+).*#\1#' <<< "$UNI_API_BASE")"
  if getent hosts "$host" >/dev/null; then pass "DNS resolves $host"; else fail "DNS cannot resolve $host"; fi
  # Credentials go in on stdin so they never show up in the process list. The empty body costs
  # no tokens: valid credentials get a validation error (4xx), invalid ones 401/403.
  timing="$(printf 'header = "X-Client-ID: %s"\nheader = "X-Client-Secret: %s"\n' \
      "$(lab_env UNI_CLIENT_ID)" "$(lab_env UNI_API_KEY)" \
    | curl --config - -s -o /dev/null -w '%{http_code} %{time_appconnect} %{time_total}' --max-time 15 \
      -H 'Content-Type: application/json' -d '{}' "${UNI_API_BASE%/}/api/v1/llm/chat" 2>/dev/null)"
  read -r status tls total <<< "$timing"
  if [[ "$status" == "401" || "$status" == "403" ]]; then
    fail "uni API rejects the credentials (HTTP $status)" "Check UNI_CLIENT_ID and UNI_API_KEY in .env"
  elif [[ "$status" == "404" ]]; then
    fail "uni API has no /api/v1/llm/chat (HTTP 404)" "UNI_API_BASE must be the bare host, without a path"
  elif [[ "$status" =~ ^[2-4][0-9][0-9]$ ]]; then
    pass "uni API answers (HTTP $status, TLS ${tls}s, total ${total}s)"
  else
    fail "uni API not reachable (HTTP ${status:-none})" "Proxy/firewall on campus? Try: curl -v ${UNI_API_BASE%/}/"
  fi
fi

report_summary
net_ok=$?

section "Containers, GPUs, models and accounts"
./check.sh
stack_ok=$?

section "Next step"
info "On a room PC (and a phone in the student WiFi) open:  http://$LAB_HOST/lab-check"
info "Everything green there = the network is ready for the lecture."
[[ $net_ok -eq 0 && $stack_ok -eq 0 ]]
