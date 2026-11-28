# Public access via a Cloudflare tunnel (opt-in overlay)

Status: approved (brainstorm 2026-11-28)
Related: the existing Caddy/n8n reverse-proxy setup in `docker-compose.yml`, the mode-override pattern
(`compose.cpu.yml`, `compose.poc.yml`), `scripts/lib.sh` `compose()`.

## Goal

Let students reach the lab's n8n over a public subdomain (e.g. `n8n.clxmi.com`) during class, as the
**single point of entry**, with the **full lab working through that domain** (editor login, the deactivated-fix
workflow edits, re-index/evaluate, and the webhook pages — chunk inspector and evaluation results). Protect it
with HTTP basic auth (one shared class credential). The whole thing is an **opt-in overlay** that is trivially
removable afterwards, with nothing installed on the tower host (a `cloudflared` container does the tunnelling).

## Mechanism

One switch: **`PUBLIC_HOST` in `.env`**.
- Blank → today's LAN-only lab, completely unchanged.
- Set (e.g. `n8n.clxmi.com`) → `scripts/lib.sh` `compose()` appends `-f compose.tunnel.yml`, which turns n8n's
  canonical host into the public `https://` domain, swaps Caddy to a basic-auth config, and starts `cloudflared`.

This is orthogonal to `LAB_MODE`, so on the tower it runs in `gpu` mode. Cloudflare terminates TLS at its edge;
the tunnel forwards to `http://caddy:80` internally (no host ports opened, no inbound firewall change).

## Non-goals

- Not Cloudflare Access / Zero-Trust SSO (chosen: Caddy basic auth).
- Not automating the Cloudflare dashboard (creating the tunnel + the `n8n.clxmi.com` public-hostname route is a
  one-time manual GUI step; the token it yields is all the repo needs).
- Not a separate webhook hostname / dual-host setup (single canonical public host; LAN-IP direct access is
  deprecated while the overlay is on — accepted).

## Changes

### 1. `compose.tunnel.yml` (new, committed, inert until `PUBLIC_HOST` is set)

A compose override adding/overriding three services:

```yaml
services:
  cloudflared:
    image: cloudflare/cloudflared:${CLOUDFLARED_VERSION}
    restart: unless-stopped
    command: tunnel --no-autoupdate run --token ${TUNNEL_TOKEN:?set TUNNEL_TOKEN in .env for the tunnel}
    depends_on: [caddy]

  caddy:
    volumes:
      - ./caddy/Caddyfile.public:/etc/caddy/Caddyfile:ro   # replaces the base Caddyfile mount
    environment:
      BASIC_AUTH_USER: ${BASIC_AUTH_USER:?set BASIC_AUTH_USER in .env}
      BASIC_AUTH_HASH: ${BASIC_AUTH_HASH:?set BASIC_AUTH_HASH in .env}

  n8n:
    environment:
      N8N_HOST: ${PUBLIC_HOST}
      N8N_PROTOCOL: https
      N8N_WEBHOOK_URL: https://${PUBLIC_HOST}/
      N8N_EDITOR_BASE_URL: https://${PUBLIC_HOST}/
      N8N_SECURE_COOKIE: "true"
      N8N_PROXY_HOPS: "2"
```

Notes:
- The base n8n `environment` is a **map**, so compose merges these keys over the base (overriding `N8N_HOST`,
  `N8N_PROTOCOL`, `N8N_WEBHOOK_URL`, `N8N_SECURE_COOKIE`, `N8N_PROXY_HOPS` and adding `N8N_EDITOR_BASE_URL`).
- `N8N_PROXY_HOPS=2` reflects Cloudflare + Caddy in front of n8n (to verify on the tower; the explicit
  `N8N_WEBHOOK_URL`/`N8N_EDITOR_BASE_URL` make URL generation correct regardless).
- The caddy volume override **replaces** the base single-file mount with `Caddyfile.public` (same target path).

### 2. `caddy/Caddyfile.public` (new, committed)

Same routing as the base `caddy/Caddyfile`, plus a site-level basic-auth gate:

```
:80 {
	basic_auth {
		{$BASIC_AUTH_USER} {$BASIC_AUTH_HASH}
	}
	handle /lab-check* {
		reverse_proxy labcheck:8080
	}
	handle {
		reverse_proxy n8n:5678
	}
}
```

- Caddy 2.11 → `basic_auth` (newer spelling). Env read via the **`{$VAR}`** form (the `{env.VAR}` form is
  buggy for this). The hash is bcrypt from `caddy hash-password`.
- `:80` site address (a port, not a hostname) means **no auto-HTTPS** is attempted — correct, since Cloudflare
  does TLS and the tunnel speaks http to Caddy.
- Basic auth sits at site level so it also covers the webhook pages (students' browsers cache the credential
  after the first prompt, so the chunk-inspector / results pages still load; websocket push upgrades carry the
  cached `Authorization` header too — to verify).
- The `$` in the bcrypt hash: pass it from `.env` into the caddy container env and reference it with `{$...}`.
  Single-quote the value in `.env`. If docker-compose `${BASIC_AUTH_HASH}` interpolation mangles the `$`,
  fall back to an `env_file:` on the caddy service (resolved during implementation by testing).

### 3. `scripts/lib.sh` — include the overlay when `PUBLIC_HOST` is set

In `compose()`, after the `LAB_MODE` override files:

```bash
[[ -n "$(lab_env PUBLIC_HOST)" ]] && files+=(-f "$LAB_ROOT/compose.tunnel.yml")
```

So the overlay applies in any `LAB_MODE`, driven solely by `PUBLIC_HOST`.

### 4. `.env.example` additions

A commented "public access" block (LAN-only stays the default) plus a pinned cloudflared version:

```bash
# --- Public access via a Cloudflare tunnel (optional; leave PUBLIC_HOST blank for LAN-only) ---
# PUBLIC_HOST=n8n.clxmi.com        # the public subdomain; set this to turn the overlay on
# TUNNEL_TOKEN=                    # Cloudflare Zero Trust > Networks > Tunnels (the tunnel token)
# BASIC_AUTH_USER=class            # shared class username
# BASIC_AUTH_HASH=                 # docker run --rm caddy:2.11.9-alpine caddy hash-password --plaintext 'PASS'
CLOUDFLARED_VERSION=2025.x.x       # pin to a current cloudflare/cloudflared tag
```

### 5. `setup.sh` — validation + guidance when the overlay is on

When `PUBLIC_HOST` is set, require `TUNNEL_TOKEN`, `BASIC_AUTH_USER`, `BASIC_AUTH_HASH` (die with a clear
message otherwise), mirroring the existing uni-var check. If `BASIC_AUTH_HASH` is empty, print the exact
`caddy hash-password` one-liner. This runs regardless of `LAB_MODE`.

### 6. `show-access.sh` / `handouts.sh` — reflect the public URL

When `PUBLIC_HOST` is set, the student-facing access URL becomes `https://${PUBLIC_HOST}` (instead of the LAN
`http://${LAB_HOST}`), and the handout notes the shared basic-auth username/password gate. When unset, behaviour
is unchanged. (Read both scripts first; follow their existing output format.)

### 7. `README.md` — a "Public access (optional)" section

Document: the one-time Cloudflare dashboard steps (create tunnel, add public hostname `n8n.clxmi.com →
http://caddy:80`, copy token), the hash command, the `.env` lines, `./setup.sh`, and the cleanup (blank the
`.env` lines + `./setup.sh` → overlay gone; delete the tunnel in the dashboard). Note it makes the public domain
the sole entry point in class.

### 8. `check.sh` (optional, nice-to-have)

When `PUBLIC_HOST` is set, add a check that the `cloudflared` container is running (so a broken tunnel surfaces
in the standard health check). Low priority; include only if it fits cleanly.

## The operator's one-time flow (tower)

1. Cloudflare Zero Trust → Networks → Tunnels → create tunnel → add public hostname
   `n8n.clxmi.com` → service `http://caddy:80` → copy the token.
2. `docker run --rm caddy:2.11.9-alpine caddy hash-password --plaintext 'classpass'`.
3. In `.env`: `PUBLIC_HOST=n8n.clxmi.com`, `TUNNEL_TOKEN=…`, `BASIC_AUTH_USER=class`, `BASIC_AUTH_HASH='…'`.
4. `./setup.sh` → `./check.sh`. Students open `https://n8n.clxmi.com`, pass basic auth once, log in normally.

**Cleanup:** blank those four `.env` lines, `./setup.sh` (overlay off, back to LAN), delete the tunnel in the
dashboard.

## Verification

Testable **locally** (laptop), without a real tunnel:
1. `docker compose … config` with `PUBLIC_HOST` set merges cleanly (the three service overrides apply; the
   `:?` guards fire when the vars are missing).
2. Bring the overlay stack up **without** cloudflared (or expect cloudflared to crash-loop on a placeholder
   token — ignore it): `curl` Caddy on `:80` → **401 without** credentials, **200 with** `-u user:pass`; and
   through the authed Caddy, n8n's login page and a webhook page load.
3. Full existing suite (`./run-tests.sh`) stays green (the overlay is inert when `PUBLIC_HOST` is unset, which
   is the default in `.env.example` and CI).

Confirmed **on the tower** (needs the real token + `clxmi.com`): `https://n8n.clxmi.com` serves the editor,
login works (secure cookie over real TLS), students can run the whole lecture flow, webhook pages load, and the
websocket push works.

## Risks

- **bcrypt `$` escaping** through docker-compose/.env — mitigated by `{$VAR}` + quoting, with `env_file`
  fallback; nailed down by the local 401/200 test.
- **`N8N_PROXY_HOPS` value** — 2 is the expected Cloudflare+Caddy chain; explicit webhook/editor URLs make URL
  generation robust even if the hop count is off; confirm on the tower.
- **Basic auth vs websockets / webhook pages** — browsers cache the credential; verify the push and the
  chunk-inspector page both work behind auth on the tower.
- **Security** — a teaching n8n with known `studentXX` accounts exposed publicly; basic auth is the coarse gate,
  it's a throwaway lab, and the overlay is removed after class. Accepted.
- **cloudflared token** misconfig → crash-loop; surfaced by the optional `check.sh` check and `docker compose ps`.
