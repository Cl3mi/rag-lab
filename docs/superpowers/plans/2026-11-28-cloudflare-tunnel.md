# Cloudflare Tunnel Overlay — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an opt-in overlay so that setting `PUBLIC_HOST` in `.env` exposes the lab's n8n at a public `https://` subdomain (via a `cloudflared` container) behind Caddy basic auth, as the single class entry point, with the full lab working through the domain. Blank `PUBLIC_HOST` = today's LAN-only lab, unchanged.

**Architecture:** A committed-but-inert compose override (`compose.tunnel.yml`) + a basic-auth Caddy config (`caddy/Caddyfile.public`). `scripts/lib.sh` includes the override whenever `PUBLIC_HOST` is set (orthogonal to `LAB_MODE`). The override adds the `cloudflared` service, points n8n's canonical host at the public domain, and swaps Caddy to the basic-auth config via a `command` override (not a volume replace). The provisioner's `public_url` follows `PUBLIC_HOST` so handouts/QR show the public URL.

**Tech Stack:** Docker Compose overrides, Caddy 2.11 (`basic_auth`), cloudflare/cloudflared, n8n 2.48 env, Python (provisioner Settings), bash.

**Spec:** `docs/superpowers/specs/2026-11-28-cloudflare-tunnel-design.md`

**Branch:** `cloudflare-tunnel` (already created off master).

**Key facts the engineer must respect:**
- n8n's base `environment` is a **map**, so override keys merge over the base. Compose merges `volumes` lists by container-path, which is ambiguous for two sources at the same target — so we mount `Caddyfile.public` at a **distinct path** and override Caddy's `command` to use it, rather than re-mounting `/etc/caddy/Caddyfile`.
- bcrypt hashes contain `$`. To avoid docker-compose interpolation mangling them, Caddy gets `BASIC_AUTH_USER`/`BASIC_AUTH_HASH` via **`env_file: .env`** (same pattern the provisioner uses), and the Caddyfile reads them with the **`{$VAR}`** form.
- The provisioner service already has `env_file: .env`, so `PUBLIC_HOST` reaches it automatically.
- Do not commit secrets: `TUNNEL_TOKEN`, `BASIC_AUTH_HASH`, `PUBLIC_HOST` live in `.env` (gitignored); `.env.example` only has commented placeholders.

---

## Task 1: Provisioner `public_url` follows `PUBLIC_HOST`

**Files:**
- Modify: `provisioner/lab/config.py`
- Test: `provisioner/tests/test_config.py`

- [ ] **Step 1: Write the failing tests** — add to `provisioner/tests/test_config.py` (follow the file's existing style for building a Settings/env; it already constructs env dicts for `from_env`):

```python
def test_public_url_defaults_to_lan_host(base_env):
    base_env.pop("PUBLIC_HOST", None)
    s = Settings.from_env(base_env)
    assert s.public_url == f"http://{s.lab_host}/"


def test_public_url_uses_https_public_host_when_set(base_env):
    base_env["PUBLIC_HOST"] = "n8n.clxmi.com"
    s = Settings.from_env(base_env)
    assert s.public_url == "https://n8n.clxmi.com/"
```

(If the file has no `base_env` fixture, reuse whatever minimal valid env the existing `from_env` tests use — copy that dict and add/remove `PUBLIC_HOST`.)

- [ ] **Step 2: Run tests, verify they fail**

Run: `docker build -q -t rag-lab-provisioner-test -f provisioner/Dockerfile.test provisioner && docker run --rm -v "$PWD/workflows:/workflows:ro" -v "$PWD/corpus/golden-set.yaml:/golden-set.yaml:ro" rag-lab-provisioner-test pytest -q tests/test_config.py`
Expected: FAIL (`PUBLIC_HOST` not read; `public_url` ignores it).

- [ ] **Step 3: Implement in `provisioner/lab/config.py`**

Add a field at the END of the Settings field list (defaulted, so field ordering stays valid):

```python
    public_host: str = ""
```

Change the `public_url` property:

```python
    @property
    def public_url(self) -> str:
        return f"https://{self.public_host}/" if self.public_host else f"http://{self.lab_host}/"
```

In `from_env`'s `cls(...)` call, add:

```python
            public_host=optional("PUBLIC_HOST", ""),
```

- [ ] **Step 4: Run tests, verify green**

Run the Task-1 test command from Step 2, then the full provisioner suite:
`docker run --rm -v "$PWD/workflows:/workflows:ro" -v "$PWD/corpus/golden-set.yaml:/golden-set.yaml:ro" rag-lab-provisioner-test pytest -q`
Expected: PASS (175 + 2 new). `handouts` now renders the public URL automatically because `__main__.py` passes `settings.public_url`.

- [ ] **Step 5: Commit**

```bash
git add provisioner/lab/config.py provisioner/tests/test_config.py
git commit -m "feat(provisioner): public_url follows PUBLIC_HOST (https public domain)"
```

---

## Task 2: The overlay files (`compose.tunnel.yml`, `caddy/Caddyfile.public`, `.env.example`)

**Files:**
- Create: `compose.tunnel.yml`
- Create: `caddy/Caddyfile.public`
- Modify: `.env.example`

- [ ] **Step 1: Pick and verify the cloudflared image tag**

Run: `docker pull cloudflare/cloudflared:2025.8.1 && docker image inspect cloudflare/cloudflared:2025.8.1 --format '{{.Id}}'`
If that tag does not exist, run `docker pull cloudflare/cloudflared:latest`, then `docker run --rm cloudflare/cloudflared:latest --version` and pin to the exact version it prints. Record the chosen tag as `<CFD_TAG>` for use below.

- [ ] **Step 2: Create `caddy/Caddyfile.public`** (same routes as `caddy/Caddyfile` plus a site-level basic-auth gate):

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

- [ ] **Step 3: Create `compose.tunnel.yml`**

```yaml
# Opt-in public access overlay. Included by scripts/lib.sh whenever PUBLIC_HOST is set in .env.
# Exposes n8n at https://${PUBLIC_HOST} via a Cloudflare tunnel, behind Caddy basic auth.
services:
  cloudflared:
    image: cloudflare/cloudflared:${CLOUDFLARED_VERSION}
    restart: unless-stopped
    command: tunnel --no-autoupdate run --token ${TUNNEL_TOKEN:?set TUNNEL_TOKEN in .env to use the tunnel}
    depends_on: [caddy]

  caddy:
    # Use a distinct config path + command override (not a volume replace) to avoid ambiguous
    # same-target volume merging. env_file gives Caddy BASIC_AUTH_USER/HASH without compose
    # interpolating the bcrypt "$".
    env_file: .env
    volumes:
      - ./caddy/Caddyfile.public:/etc/caddy/Caddyfile.public:ro
    command: ["caddy", "run", "--config", "/etc/caddy/Caddyfile.public", "--adapter", "caddyfile"]

  n8n:
    environment:
      N8N_HOST: ${PUBLIC_HOST}
      N8N_PROTOCOL: https
      N8N_WEBHOOK_URL: https://${PUBLIC_HOST}/
      N8N_EDITOR_BASE_URL: https://${PUBLIC_HOST}/
      N8N_SECURE_COOKIE: "true"
      N8N_PROXY_HOPS: "2"
```

- [ ] **Step 4: Add to `.env.example`** (near the other service versions + a commented public block):

```bash
CLOUDFLARED_VERSION=<CFD_TAG>

# --- Public access via a Cloudflare tunnel (optional; leave PUBLIC_HOST blank for LAN-only) ---
# Create the tunnel in Cloudflare Zero Trust > Networks > Tunnels, add a public hostname
# (your subdomain) -> service http://caddy:80, and copy the tunnel token below.
# Generate BASIC_AUTH_HASH with:
#   docker run --rm caddy:2.11.9-alpine caddy hash-password --plaintext 'YOUR-CLASS-PASSWORD'
# PUBLIC_HOST=n8n.clxmi.com
# TUNNEL_TOKEN=
# BASIC_AUTH_USER=class
# BASIC_AUTH_HASH=
```

(Put `CLOUDFLARED_VERSION` uncommented so the image resolves; the rest stays commented so LAN-only is the default.)

- [ ] **Step 5: Verify the merge is valid (non-invasive — does not touch the running stack)**

Run (vars inline, so nothing in `.env`/the live stack changes):
```bash
PUBLIC_HOST=n8n.example.com TUNNEL_TOKEN=dummy BASIC_AUTH_USER=class BASIC_AUTH_HASH='x' CLOUDFLARED_VERSION=<CFD_TAG> \
  docker compose -f docker-compose.yml -f compose.cpu.yml -f compose.tunnel.yml config >/dev/null && echo "compose config OK"
```
Expected: `compose config OK`. Confirm in a full `… config` dump that n8n's `N8N_HOST`/`N8N_WEBHOOK_URL`/`N8N_EDITOR_BASE_URL` are the public values, caddy's `command` points at `Caddyfile.public`, and the `cloudflared` service exists.

- [ ] **Step 6: Verify basic auth (non-invasive standalone Caddy on the lab network)**

Generate a throwaway hash and run a standalone Caddy using `Caddyfile.public`, attached to the running lab network so `reverse_proxy n8n:5678` resolves:
```bash
HASH="$(docker run --rm caddy:2.11.9-alpine caddy hash-password --plaintext testpass)"
NET="$(docker network ls --format '{{.Name}}' | grep -i rag-lab | head -1)"
docker run -d --name caddy-authtest --network "$NET" \
  -e BASIC_AUTH_USER=class -e BASIC_AUTH_HASH="$HASH" \
  -v "$PWD/caddy/Caddyfile.public:/etc/caddy/Caddyfile.public:ro" \
  -p 8081:80 caddy:2.11.9-alpine caddy run --config /etc/caddy/Caddyfile.public --adapter caddyfile
sleep 2
echo "no creds:"; curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8081/
echo "with creds:"; curl -s -o /dev/null -w '%{http_code}\n' -u class:testpass http://localhost:8081/
docker rm -f caddy-authtest
```
Expected: **401** without creds, **200** (or a normal n8n redirect, not 401) with creds. If the hash's `$` caused a Caddy startup error (`docker logs caddy-authtest`), that confirms the env path — but with `env_file`/`-e` as above it should be clean.

- [ ] **Step 7: Commit**

```bash
git add compose.tunnel.yml caddy/Caddyfile.public .env.example
git commit -m "feat: compose.tunnel.yml + Caddyfile.public for public access with basic auth"
```

---

## Task 3: Wire the overlay in + validate it in `setup.sh`

**Files:**
- Modify: `scripts/lib.sh`
- Modify: `setup.sh`

- [ ] **Step 1: Include the overlay in `scripts/lib.sh` `compose()`**

In the `compose()` function, after the `case "${mode:-gpu}" in … esac` that builds `files`, and before the `docker compose "${files[@]}" "$@"` call, add:

```bash
  [[ -n "$(lab_env PUBLIC_HOST)" ]] && files+=(-f "$LAB_ROOT/compose.tunnel.yml")
```

- [ ] **Step 2: Verify the include fires only when PUBLIC_HOST is set**

Non-invasive check with a temporary env file:
```bash
# Should NOT include compose.tunnel.yml:
bash -c 'source scripts/lib.sh; LAB_ROOT="'"$PWD"'"; lab_env(){ echo ""; }; files=(); :' 2>/dev/null || true
```
Simpler, authoritative check: temporarily `grep` the running compose file list. Instead, assert by reading: confirm the new line is present and uses `lab_env PUBLIC_HOST`. Then, in Task 5's end-to-end step, a `… config` with `PUBLIC_HOST` set in a temp `.env` confirms inclusion. (No unit harness exists for `compose()`; the config dump in Task 2 Step 5 already exercises the override, and Task 5 confirms lib.sh selects it.)

- [ ] **Step 3: Validate required vars in `setup.sh` when the overlay is on**

Find the existing gpu-mode uni-var validation block (it checks `UNI_API_BASE`/`UNI_API_KEY`/`UNI_CLIENT_ID`). Add, near it but **mode-independent** (run it regardless of `LAB_MODE`, e.g. right after `MODE=…` is resolved):

```bash
if [[ -n "$(lab_env PUBLIC_HOST)" ]]; then
  if [[ -z "$(lab_env TUNNEL_TOKEN)" || -z "$(lab_env BASIC_AUTH_USER)" || -z "$(lab_env BASIC_AUTH_HASH)" ]]; then
    echo "PUBLIC_HOST is set, so the Cloudflare tunnel overlay is on. It also needs:"
    echo "  TUNNEL_TOKEN      (Cloudflare Zero Trust > Networks > Tunnels)"
    echo "  BASIC_AUTH_USER   (shared class username)"
    echo "  BASIC_AUTH_HASH   generate with:"
    echo "    docker run --rm caddy:${CADDY_VERSION:-2.11.9-alpine} caddy hash-password --plaintext 'YOUR-PASSWORD'"
    die "Set TUNNEL_TOKEN, BASIC_AUTH_USER and BASIC_AUTH_HASH in .env (or blank PUBLIC_HOST for LAN-only)."
  fi
fi
```

(Use the script's existing `die`/`lab_env` helpers; match surrounding style. `CADDY_VERSION` is read from `.env`.)

- [ ] **Step 4: Verify**

Run shellcheck via the host test suite, and a manual check:
```bash
# with PUBLIC_HOST set but creds missing -> should die with the guidance:
printf 'LAB_HOST=x\nLAB_OWNER_EMAIL=o@x.y\nLAB_OWNER_PASSWORD=Abcdefg1\nPUBLIC_HOST=n8n.clxmi.com\n' > /tmp/tunnel-test.env
# (Inspect setup.sh logic by reading; a full ./setup.sh run needs the real stack, so a read-through + shellcheck suffices here.)
./run-tests.sh 2>&1 | tail -5   # host script tests (shellcheck) stay green
```
Expected: host tests green; the new block reads correctly.

- [ ] **Step 5: Commit**

```bash
git add scripts/lib.sh setup.sh
git commit -m "feat: include tunnel overlay when PUBLIC_HOST set; validate its vars in setup.sh"
```

---

## Task 4: Operator UX — `show-access.sh` public URL + `README`

**Files:**
- Modify: `show-access.sh`
- Modify: `README.md`

- [ ] **Step 1: `show-access.sh` — use the public URL when `PUBLIC_HOST` is set**

Near the end, where it does `lab access --url "http://$chosen/"` and prints the test-page line, branch on `PUBLIC_HOST`:

```bash
public_host="$(lab_env PUBLIC_HOST)"
section "Students open"
if [[ -n "$public_host" ]]; then
  access_url="https://$public_host/"
  lab access --url "$access_url" --png /state/access.png
  info "QR code for slides: state/access.png"
  info "Behind Cloudflare basic auth - username: $(lab_env BASIC_AUTH_USER)  (password: the one you hashed into BASIC_AUTH_HASH)"
else
  access_url="http://$chosen/"
  lab access --url "$access_url" --png /state/access.png
  info "QR code for slides: state/access.png"
  info "Network test page:  http://$chosen/lab-check"
fi
```

(Keep the earlier LAB_HOST/`--apply`/`--mdns` logic as-is — it still governs the LAN host that n8n uses internally. Only the final "Students open" URL switches to the public domain.)

- [ ] **Step 2: Verify `show-access.sh` output**

With the current `.env` (PUBLIC_HOST unset) it must be unchanged:
`./show-access.sh | tail -5` → still shows the `http://<ip>/` URL and the `/lab-check` line.
(The public branch is read-verified; a live `PUBLIC_HOST` run happens on the tower.)

- [ ] **Step 3: `README.md` — add a "Public access (optional)" subsection**

Under the setup/running area (near the Uni API setup or Running-the-lecture section), add a concise subsection documenting:
- what it does (public single entry point via Cloudflare tunnel, basic auth);
- one-time Cloudflare steps: create tunnel, add public hostname `n8n.clxmi.com` → `http://caddy:80`, copy token;
- `docker run --rm caddy:2.11.9-alpine caddy hash-password --plaintext 'PASS'`;
- set `PUBLIC_HOST`, `TUNNEL_TOKEN`, `BASIC_AUTH_USER`, `BASIC_AUTH_HASH` in `.env`, run `./setup.sh`;
- note the public domain becomes the sole entry point in class;
- cleanup: blank those `.env` lines + `./setup.sh` (back to LAN), delete the tunnel in the dashboard.

- [ ] **Step 4: Commit**

```bash
git add show-access.sh README.md
git commit -m "docs: student access + README reflect the public tunnel URL"
```

---

## Task 5: Optional `check.sh` cloudflared check + end-to-end verification

**Files:**
- Modify: `provisioner/lab/checks.py` and/or `check.sh` (optional, only if it fits cleanly)

- [ ] **Step 1 (optional): cloudflared health in `check.sh`**

If there is a clean place in the containers section of `check.sh` (the `== Containers` block), add a check that runs only when `PUBLIC_HOST` is set: assert the `cloudflared` container is running (`compose ps -q --status running cloudflared` non-empty). If it does not fit cleanly in the existing structure, SKIP this step and note it — it is explicitly optional in the spec.

- [ ] **Step 2: Full suite green with the overlay OFF (default)**

Confirm `.env` has `PUBLIC_HOST` blank (default), then:
Run: `./run-tests.sh`
Expected: all suites green (overlay inert). The provisioner suite includes Task 1's new tests.

- [ ] **Step 3: Re-confirm the overlay merges and basic auth works**

Re-run Task 2 Step 5 (compose config) and Step 6 (standalone basic-auth 401/200) to confirm nothing regressed after the lib.sh/setup.sh wiring.

- [ ] **Step 4: Confirm no secrets staged / working tree clean**

`git status` → clean. `git grep -nE 'TUNNEL_TOKEN=.|BASIC_AUTH_HASH=.' -- . ':!*.example' ':!docs/**'` returns nothing (no real token/hash committed).

- [ ] **Step 5: Finish**

Hand off to `superpowers:finishing-a-development-branch`.

---

## Self-review notes

- **Spec coverage:** §1 compose.tunnel.yml → Task 2; §2 Caddyfile.public → Task 2; §3 lib.sh → Task 3; §4 .env.example → Task 2; §5 setup.sh → Task 3; §6 show-access/handouts → Task 1 (handouts via public_url) + Task 4 (show-access); §7 README → Task 4; §8 optional check.sh → Task 5.
- **Volume-merge safety:** avoided by distinct `Caddyfile.public` path + `command` override (not re-mounting `/etc/caddy/Caddyfile`).
- **bcrypt `$` safety:** Caddy reads creds via `env_file: .env` + `{$VAR}`, bypassing compose interpolation.
- **Tower-only unknowns:** real tunnel end-to-end, `N8N_PROXY_HOPS=2`, secure-cookie login over real TLS, websocket push + webhook pages behind basic auth — all noted; local steps verify everything else.
- **Default-off invariant:** `.env.example` keeps `PUBLIC_HOST` commented; CI/`run-tests.sh` run with the overlay inert.
