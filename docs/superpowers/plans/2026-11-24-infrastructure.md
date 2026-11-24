# RAG Lab Infrastructure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

> **Code blocks in this plan are first drafts; the code on the branch is authoritative.** Known-wrong drafts: Task 11 LiteLLM `ollama/` embedding routes (n8n gets garbage vectors - use `openai/<model>` via Ollama's /v1), Task 14 GPU probe without `--entrypoint nvidia-smi`.

**Goal:** One git repo that brings up the complete RAG lab stack (n8n + LiteLLM + Ollama + Qdrant + Docling + Caddy) on the tower with `./setup.sh`, provisions 10 isolated n8n accounts with ready-made credentials, and ships scripts to reset accounts, check the stack and diagnose the network.

**Architecture:** Docker Compose runs all services; Caddy on port 80 is the only entry point for students. A Python "provisioner" container (Compose profile `tools`) talks to the services over the internal network and does all account and credential work through their HTTP APIs. Thin bash scripts in the repo root wrap Compose and the provisioner, and host-only checks (interfaces, firewall, GPUs) live in bash. Spec: `docs/superpowers/specs/2026-11-24-n8n-rag-lab-design.md` (§2, §5).

**Tech Stack:** Docker Compose v2, n8n 2.48.8, Postgres 17, LiteLLM v1.108.16, Ollama 0.40.17, Qdrant v1.20.2, Docling Serve v1.39.0, Caddy 2.11.9, Python 3.12 (httpx, qrcode, aiohttp, pytest), bash.

**Scope:** Sub-project 1 of 3. The real RAG workflows (sub-project 3) and the documents (sub-project 2) come in later plans. This plan ships one placeholder workflow, `00 Connection test`, to prove credentials work.

---

## Verified facts (spike on 2026-11-24 against n8n 2.48.8)

These were tested against a live container. The code below relies on them:

- `GET /healthz` answers before migrations finish. Use **`GET /healthz/readiness`**.
- Owner: `POST /rest/owner/setup` `{email, firstName, lastName, password}`.
- Login: `POST /rest/login` `{emailOrLdapLoginId, password}`. The session is a cookie.
- Invite: `POST /rest/invitations` `[{email, role: "global:member"}]` → `data[0].user.inviteAcceptUrl` contains `?token=<jwt>`.
- Accept: **`POST /rest/invitations/accept`** `{token, firstName, lastName, password}`. The old `/rest/invitations/:id/accept` returns 404.
- Credentials: `POST /rest/credentials` `{name, type, data}` → `data.id`; `GET` lists; `DELETE /rest/credentials/:id`.
  - `openAiApi` fields: `apiKey`, `url` (base URL), `organizationId`, `header`, ….
  - `qdrantApi` fields: `apiKey`, `qdrantUrl`.
- Workflows: `POST /rest/workflows` `{name, nodes, connections, settings}`. **Delete requires archiving first:** `POST /rest/workflows/:id/archive`, then `DELETE /rest/workflows/:id`.
- Members see only their own credentials and workflows. The owner sees all.
- **Accepting an invitation sets `n8n-auth` for the invitee** (verified). `accept_invitation` therefore uses a separate cookie jar, so the owner session survives.
- `GET /rest/users` is paginated: the default is 10 items (`{count, items}`). The client passes `take=100` (verified with 11 users).
- **Login rate limit:** 5 logins per minute **per email** (and 1000 per 5 minutes per IP). The 6th returns 429; a wrong password returns 401. The provisioner logs each account in at most once per run and retries a 429 after `Retry-After`.
- `PATCH /rest/credentials/:id` `{name, type, data}` updates in place and keeps the id. `?includeData=true` redacts secrets.
- Archived workflows are hidden from `GET /rest/workflows`; list them with `?filter={"isArchived":true}`.
- `DELETE /rest/users/:id` works (verified in Task 18 Step 7). Without a transfer target it also deletes the user's workflows and credentials.
- **Invitation rate limit:** `POST /rest/invitations` allows **10 requests per 5 minutes per IP** (`/rest/invitations/accept`: 100 per minute per IP). A fresh setup uses all 10, so a second round of invites within 5 minutes gets 429 with `Retry-After` (seconds) plus `X-RateLimit-Limit/-Remaining/-Reset` headers. `invite()` waits it out (verified in Task 18).
- Rate limits only apply when n8n runs in production mode (the Docker image does). They use express-rate-limit's in-memory store (read from the n8n 2.48.8 source; that a restart clears them is inferred, not tested).
- Running a workflow over REST works: `POST /rest/workflows/:id/run` `{workflowData: <GET /rest/workflows/:id data>, triggerToStartFrom: {name: "<trigger node>"}}` → `{executionId}`. Then `GET /rest/executions/:id` returns `status` and `data`, where `data` is a "flatted" JSON string (strings inside containers are indexes into the top-level array).
- LiteLLM v1.108.16 (verified in Task 18):
  - `GET /key/info?key=<unknown>` → **404**, so `key_is_valid` returns False.
  - `POST /key/generate` with a `key_alias` that already exists → **400** ("Unique key aliases across all keys are required"). After a lost state file, the old keys still hold the aliases, so `_ensure_key` first deletes them with `POST /key/delete {"key_aliases": [alias]}` (→ 200 `{"deleted_keys": [...]}`, or 404 when there is no such key).
  - `POST /key/delete {"keys": [<unknown>]}` → 404.
- Docling Serve v1.39.0 (CPU image): `GET /health` → 200 `{"status":"ok"}`, so the Compose healthcheck reports `healthy`.
- `GET /rest/users` returns `data` either as a list or as `{items: [...]}`, so handle both.
- Password policy: 8–64 characters, at least one digit and one uppercase letter.
- The image tags in `.env.example` (Task 1) were checked with `docker manifest inspect`. The Docling GPU image exists only as `-cu128`/`-cu130` (no cu124/cu126).

## File structure

```
.env.example                  # all settings + pinned versions (committed)
.gitignore
README.md                     # instructor runbook
docker-compose.yml            # all services (GPU mode)
compose.cpu.yml               # override: no GPUs, CPU Docling image
compose.dev.yml               # override: mock chat model (no uni key needed)
caddy/Caddyfile
postgres/init-litellm-db.sh
litellm/config.yaml           # real config: uni chat models + Ollama embeddings
litellm/config.dev.yaml       # dev config: mock chat model + Ollama embeddings
labcheck/                     # tiny aiohttp app for /lab-check (browser network test)
  Dockerfile  requirements.txt  app.py  static/index.html  test_app.py
provisioner/
  Dockerfile  requirements.txt
  lab/__init__.py  lab/__main__.py   # CLI entry: python -m lab <cmd>
  lab/config.py        # Settings from env
  lab/accounts.py      # account list, passwords, state file
  lab/n8n.py           # n8n REST client
  lab/litellm.py       # LiteLLM client (keys, chat, embeddings)
  lab/qdrant.py        # Qdrant client (readiness, delete collection)
  lab/templates.py     # workflow template rendering
  lab/provision.py     # setup / reset / revoke orchestration
  lab/checks.py        # stack + per-account + load checks
  lab/access.py        # QR code output
  lab/handouts.py      # printable access cards (HTML)
  tests/               # pytest, one file per module
workflows/00-connection-test.json
scripts/lib.sh                # shared bash helpers (compose wrapper, report, env, IP detection)
setup.sh  reset.sh  check.sh  show-access.sh  diagnose-network.sh  handouts.sh  revoke-keys.sh
tests/test_lib_sh.py          # host-side pytest for scripts/lib.sh
lab/docs/.gitkeep  lab/docs-later/.gitkeep
state/                        # gitignored: accounts.json, handouts.html, access.png
```

Provisioner tests run inside its container: `docker compose run --rm --no-deps --build provisioner pytest -q`. **Since Task 11, use `./run-tests.sh` instead.** It runs all suites without needing a `.env`. Never fill `.env` with placeholder secrets, because `setup.sh` only fills *empty* values.
The repo's `workflows/` folder is mounted at `/workflows` so template tests can read the shipped templates.
From Task 11 on, the provisioner service reads `.env`, so it must exist (`touch .env` before `setup.sh` has run once).

---

### Task 1: Repo skeleton and pinned versions

**Files:**
- Create: `.gitignore`, `.env.example`, `lab/docs/.gitkeep`, `lab/docs-later/.gitkeep`, `state/.gitkeep`, `workflows/.gitkeep`

- [ ] **Step 1: Create `.gitignore`**

```gitignore
.env
state/*
!state/.gitkeep
__pycache__/
.pytest_cache/
*.pyc
```

- [ ] **Step 2: Create `.env.example`**

```bash
# ---- Mode: gpu (tower) | cpu (laptop fallback) | dev (no uni key, mock chat model)
LAB_MODE=gpu

# ---- Address students type into the browser (IP or hostname, no http://).
# show-access.sh --apply keeps this in sync with the tower's current IP.
LAB_HOST=

# ---- University LLM API (OpenAI-compatible). Chat model IDs are listed in litellm/config.yaml.
UNI_API_BASE=
UNI_API_KEY=

# ---- Instructor (n8n owner) login
LAB_OWNER_EMAIL=instructor@lab.local
LAB_OWNER_PASSWORD=

# ---- Secrets: setup.sh fills empty values automatically
N8N_ENCRYPTION_KEY=
POSTGRES_PASSWORD=
LITELLM_MASTER_KEY=
QDRANT_API_KEY=

# ---- Models
LAB_OLLAMA_MODELS=bge-m3,nomic-embed-text
LAB_EMBED_MODELS=embed-bge-m3,embed-nomic

# ---- n8n live-update channel: websocket (default) | sse (if campus proxies break WebSockets)
N8N_PUSH_BACKEND=websocket

# ---- Pinned versions (verified 2026-11-24)
N8N_VERSION=2.48.8
POSTGRES_VERSION=17-alpine
LITELLM_IMAGE=ghcr.io/berriai/litellm:v1.108.16
OLLAMA_VERSION=0.40.17
QDRANT_VERSION=v1.20.2
DOCLING_IMAGE=quay.io/docling-project/docling-serve-cu128:v1.39.0
DOCLING_CPU_IMAGE=quay.io/docling-project/docling-serve-cpu:v1.39.0
CADDY_VERSION=2.11.9-alpine
```

- [ ] **Step 3: Create placeholder dirs**

```bash
mkdir -p lab/docs lab/docs-later state workflows
touch lab/docs/.gitkeep lab/docs-later/.gitkeep state/.gitkeep workflows/.gitkeep
```

- [ ] **Step 4: Verify the pinned images exist**

```bash
set -a; source .env.example; set +a
for img in docker.n8n.io/n8nio/n8n:$N8N_VERSION postgres:$POSTGRES_VERSION $LITELLM_IMAGE \
  ollama/ollama:$OLLAMA_VERSION qdrant/qdrant:$QDRANT_VERSION $DOCLING_IMAGE $DOCLING_CPU_IMAGE caddy:$CADDY_VERSION; do
  printf '%-60s' "$img"; docker manifest inspect "$img" >/dev/null 2>&1 && echo OK || echo MISSING
done
```
Expected: every line `OK`.

- [ ] **Step 5: Commit**

```bash
git add .gitignore .env.example lab state/.gitkeep workflows/.gitkeep
git commit -m "chore: repo skeleton with pinned image versions"
```

---

### Task 2: Provisioner package skeleton and settings

**Files:**
- Create: `provisioner/Dockerfile`, `provisioner/requirements.txt`, `provisioner/lab/__init__.py`, `provisioner/lab/config.py`, `provisioner/tests/__init__.py`, `provisioner/tests/test_config.py`, `provisioner/pytest.ini`
- Create (temporary, replaced in Task 11): `docker-compose.yml`

- [ ] **Step 1: Create `provisioner/requirements.txt`**

```
httpx==0.28.1
qrcode[pil]==8.2
pytest==8.4.2
```

- [ ] **Step 2: Create `provisioner/Dockerfile`**

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PYTHONUNBUFFERED=1
CMD ["python", "-m", "lab", "--help"]
```

- [ ] **Step 3: Create `provisioner/pytest.ini`**

```ini
[pytest]
testpaths = tests
pythonpath = .
```

- [ ] **Step 4: Create a minimal `docker-compose.yml` so tests can run** (Task 11 replaces it)

```yaml
name: rag-lab
services:
  provisioner:
    build: ./provisioner
    profiles: ["tools"]
    volumes:
      - ./workflows:/workflows:ro
```

- [ ] **Step 5: Write the failing test `provisioner/tests/test_config.py`** (also create an empty `provisioner/tests/__init__.py`, so `tests.fakes` is importable later)

```python
import pytest

from lab.config import ConfigError, Settings

BASE_ENV = {
    "LAB_HOST": "10.0.0.5",
    "LAB_OWNER_EMAIL": "instructor@lab.local",
    "LAB_OWNER_PASSWORD": "Owner-1234",
    "LITELLM_MASTER_KEY": "sk-master",
    "QDRANT_API_KEY": "qkey",
}


def test_from_env_reads_required_values_and_defaults():
    s = Settings.from_env(BASE_ENV)
    assert s.lab_host == "10.0.0.5"
    assert s.owner_password == "Owner-1234"
    assert s.n8n_url == "http://n8n:5678"
    assert s.litellm_url == "http://litellm:4000"
    assert s.qdrant_url == "http://qdrant:6333"
    assert s.email_domain == "lab.local"
    assert s.embed_models == ("embed-bge-m3", "embed-nomic")
    assert s.public_url == "http://10.0.0.5/"


def test_from_env_splits_model_lists_and_overrides_urls():
    env = dict(BASE_ENV, LAB_EMBED_MODELS=" a , b ", LAB_N8N_URL="http://localhost:1")
    s = Settings.from_env(env)
    assert s.embed_models == ("a", "b")
    assert s.n8n_url == "http://localhost:1"


def test_missing_required_value_raises_with_name():
    env = dict(BASE_ENV, LITELLM_MASTER_KEY="  ")
    with pytest.raises(ConfigError, match="LITELLM_MASTER_KEY"):
        Settings.from_env(env)
```

- [ ] **Step 6: Run it to make sure it fails**

Run: `docker compose run --rm --no-deps --build provisioner pytest -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'lab'`

- [ ] **Step 7: Implement `provisioner/lab/__init__.py`** (empty file) **and `provisioner/lab/config.py`**

```python
"""Settings for the provisioner, read from environment variables (.env)."""
import os
from dataclasses import dataclass
from typing import Mapping


class ConfigError(RuntimeError):
    pass


def _split(value: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in value.split(",") if part.strip())


@dataclass(frozen=True)
class Settings:
    lab_host: str
    owner_email: str
    owner_password: str
    litellm_master_key: str
    qdrant_api_key: str
    n8n_url: str
    litellm_url: str
    qdrant_url: str
    ollama_url: str
    docling_url: str
    email_domain: str
    state_dir: str
    workflows_dir: str
    embed_models: tuple[str, ...]
    ollama_models: tuple[str, ...]

    @property
    def public_url(self) -> str:
        return f"http://{self.lab_host}/"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env

        def required(name: str) -> str:
            value = env.get(name, "").strip()
            if not value:
                raise ConfigError(f"Missing required setting {name} (see .env.example)")
            return value

        def optional(name: str, default: str) -> str:
            return env.get(name, "").strip() or default

        return cls(
            lab_host=required("LAB_HOST"),
            owner_email=required("LAB_OWNER_EMAIL"),
            owner_password=required("LAB_OWNER_PASSWORD"),
            litellm_master_key=required("LITELLM_MASTER_KEY"),
            qdrant_api_key=required("QDRANT_API_KEY"),
            n8n_url=optional("LAB_N8N_URL", "http://n8n:5678"),
            litellm_url=optional("LAB_LITELLM_URL", "http://litellm:4000"),
            qdrant_url=optional("LAB_QDRANT_URL", "http://qdrant:6333"),
            ollama_url=optional("LAB_OLLAMA_URL", "http://ollama:11434"),
            docling_url=optional("LAB_DOCLING_URL", "http://docling:5001"),
            email_domain=optional("LAB_EMAIL_DOMAIN", "lab.local"),
            state_dir=optional("LAB_STATE_DIR", "/state"),
            workflows_dir=optional("LAB_WORKFLOWS_DIR", "/workflows"),
            embed_models=_split(optional("LAB_EMBED_MODELS", "embed-bge-m3,embed-nomic")),
            ollama_models=_split(optional("LAB_OLLAMA_MODELS", "bge-m3,nomic-embed-text")),
        )
```

- [ ] **Step 8: Run the tests**

Run: `docker compose run --rm --no-deps --build provisioner pytest -q`
Expected: `3 passed`

- [ ] **Step 9: Commit**

```bash
git add provisioner docker-compose.yml
git commit -m "feat(provisioner): package skeleton and settings"
```

---

### Task 3: Accounts, passwords and state file

**Files:**
- Create: `provisioner/lab/accounts.py`, `provisioner/tests/test_accounts.py`

- [ ] **Step 1: Write the failing test `provisioner/tests/test_accounts.py`**

```python
import json
import random
import re

from lab.accounts import ACCOUNT_NAMES, AccountStore, generate_password


def test_account_names_are_8_students_and_2_tutors():
    assert ACCOUNT_NAMES[:8] == [f"student{i:02d}" for i in range(1, 9)]
    assert ACCOUNT_NAMES[8:] == ["tutor01", "tutor02"]


def test_generated_password_meets_n8n_policy():
    rng = random.Random(1)
    for _ in range(50):
        pw = generate_password(rng)
        assert 8 <= len(pw) <= 64
        assert re.search(r"\d", pw) and re.search(r"[A-Z]", pw)


def test_store_creates_accounts_once_and_persists(tmp_path):
    path = tmp_path / "accounts.json"
    store = AccountStore.load(path, "lab.local", random.Random(1))
    first = store.get("student01")
    assert first.email == "student01@lab.local"
    assert first.collection == "student01"
    first.litellm_key = "sk-abc"
    store.save()

    again = AccountStore.load(path, "lab.local", random.Random(99))
    assert again.get("student01").password == first.password
    assert again.get("student01").litellm_key == "sk-abc"
    assert [a.name for a in again.accounts()] == ACCOUNT_NAMES
    assert json.loads(path.read_text())["student01"]["password"] == first.password


def test_display_name_splits_role_and_number():
    store = AccountStore({}, "lab.local", random.Random(1))
    assert store.get("tutor02").display_name == ("Tutor", "02")
    assert store.get("student07").display_name == ("Student", "07")
```

- [ ] **Step 2: Run it to make sure it fails**

Run: `docker compose run --rm --no-deps --build provisioner pytest -q tests/test_accounts.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'lab.accounts'`

- [ ] **Step 3: Implement `provisioner/lab/accounts.py`**

```python
"""The fixed list of lab accounts and their persisted credentials (state/accounts.json)."""
import json
import random
import re
import secrets
from dataclasses import asdict, dataclass
from pathlib import Path

ACCOUNT_NAMES = [f"student{i:02d}" for i in range(1, 9)] + ["tutor01", "tutor02"]

# Short, unambiguous words so passwords are easy to type from a printed card.
_WORDS = ["Alpe", "Berg", "Gipfel", "Hang", "Joch", "Kamm", "Moos", "Rinne", "Sattel", "Tal", "Wald", "Zirbe"]


def generate_password(rng: random.Random) -> str:
    return f"{rng.choice(_WORDS)}-{rng.randint(1000, 9999)}-{rng.choice(_WORDS).lower()}"


@dataclass
class Account:
    name: str
    email: str
    password: str
    n8n_user_id: str | None = None
    litellm_key: str | None = None

    @property
    def collection(self) -> str:
        return self.name

    @property
    def display_name(self) -> tuple[str, str]:
        role, number = re.fullmatch(r"([a-z]+)(\d+)", self.name).groups()
        return role.capitalize(), number


class AccountStore:
    def __init__(self, data: dict, email_domain: str, rng: random.Random, path: Path | None = None):
        self._path = path
        self._accounts = {}
        for name in ACCOUNT_NAMES:
            stored = data.get(name)
            if stored:
                self._accounts[name] = Account(**stored)
            else:
                self._accounts[name] = Account(name, f"{name}@{email_domain}", generate_password(rng))

    @classmethod
    def load(cls, path: Path, email_domain: str, rng: random.Random | None = None) -> "AccountStore":
        path = Path(path)
        data = json.loads(path.read_text()) if path.exists() else {}
        store = cls(data, email_domain, rng or secrets.SystemRandom(), path)
        store.save()
        return store

    def get(self, name: str) -> Account:
        return self._accounts[name]

    def accounts(self) -> list[Account]:
        return [self._accounts[name] for name in ACCOUNT_NAMES]

    def save(self) -> None:
        if self._path is None:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {name: asdict(acc) for name, acc in self._accounts.items()}
        self._path.write_text(json.dumps(payload, indent=2))
```

- [ ] **Step 4: Run the tests**

Run: `docker compose run --rm --no-deps --build provisioner pytest -q`
Expected: `7 passed`

- [ ] **Step 5: Commit**

```bash
git add provisioner
git commit -m "feat(provisioner): account list, passwords and state file"
```

---

### Task 4: n8n REST client

**Files:**
- Create: `provisioner/lab/n8n.py`, `provisioner/tests/test_n8n.py`

- [ ] **Step 1: Write the failing test `provisioner/tests/test_n8n.py`**

```python
import json

import httpx
import pytest

from lab.n8n import N8nClient, N8nError


def make_client(handler):
    return N8nClient("http://n8n", transport=httpx.MockTransport(handler))


def test_needs_owner_setup_reads_settings():
    def handler(request):
        assert request.url.path == "/rest/settings"
        return httpx.Response(200, json={"data": {"userManagement": {"showSetupOnFirstLoad": True}}})

    assert make_client(handler).needs_owner_setup() is True


def test_login_sends_email_field_and_keeps_cookie():
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.path == "/rest/login":
            assert json.loads(request.content) == {"emailOrLdapLoginId": "a@b", "password": "pw"}
            return httpx.Response(200, json={"data": {}}, headers={"set-cookie": "n8n-auth=xyz; Path=/"})
        return httpx.Response(200, json={"data": []})

    client = make_client(handler)
    client.login("a@b", "pw")
    client.list_credentials()
    assert "n8n-auth=xyz" in seen[1].headers["cookie"]


def test_invite_returns_token_from_accept_url():
    def handler(request):
        assert json.loads(request.content) == [{"email": "s@lab.local", "role": "global:member"}]
        url = "http://localhost:5678/signup?token=abc.def.ghi"
        return httpx.Response(200, json={"data": [{"user": {"id": "u1", "inviteAcceptUrl": url}, "error": ""}]})

    assert make_client(handler).invite("s@lab.local") == "abc.def.ghi"


def test_invite_error_is_raised():
    def handler(request):
        return httpx.Response(200, json={"data": [{"user": {"email": "s"}, "error": "already exists"}]})

    with pytest.raises(N8nError, match="already exists"):
        make_client(handler).invite("s")


def test_list_users_accepts_list_and_items_shapes():
    shapes = iter([{"data": [{"id": "1"}]}, {"data": {"items": [{"id": "2"}], "count": 1}}])

    def handler(request):
        return httpx.Response(200, json=next(shapes))

    client = make_client(handler)
    assert client.list_users() == [{"id": "1"}]
    assert client.list_users() == [{"id": "2"}]


def test_delete_workflow_archives_first():
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        return httpx.Response(200, json={"data": True})

    make_client(handler).delete_workflow("w1")
    assert calls == [("POST", "/rest/workflows/w1/archive"), ("DELETE", "/rest/workflows/w1")]


def test_http_error_raises_with_status_and_path():
    def handler(request):
        return httpx.Response(401, json={"message": "Wrong username or password."})

    with pytest.raises(N8nError, match=r"POST /rest/login -> 401"):
        make_client(handler).login("a", "b")
```

- [ ] **Step 2: Run it to make sure it fails**

Run: `docker compose run --rm --no-deps --build provisioner pytest -q tests/test_n8n.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'lab.n8n'`

- [ ] **Step 3: Implement `provisioner/lab/n8n.py`**

```python
"""Client for n8n's internal REST API (/rest), verified against n8n 2.48.8.

One client = one browser session (cookie jar). Create one per user you log in as.
"""
from urllib.parse import parse_qs, urlparse

import httpx


class N8nError(RuntimeError):
    pass


class N8nClient:
    def __init__(self, base_url: str, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(base_url=base_url, transport=transport, timeout=60)

    def _call(self, method: str, path: str, **kwargs):
        response = self._http.request(method, path, **kwargs)
        if response.status_code >= 400:
            raise N8nError(f"{method} {path} -> {response.status_code}: {response.text[:300]}")
        return response.json().get("data")

    def is_ready(self) -> bool:
        try:
            return self._http.get("/healthz/readiness").status_code == 200
        except httpx.HTTPError:
            return False

    def needs_owner_setup(self) -> bool:
        settings = self._call("GET", "/rest/settings")
        return bool(settings["userManagement"]["showSetupOnFirstLoad"])

    def setup_owner(self, email: str, password: str) -> None:
        body = {"email": email, "firstName": "Lab", "lastName": "Instructor", "password": password}
        self._call("POST", "/rest/owner/setup", json=body)

    def login(self, email: str, password: str) -> None:
        self._call("POST", "/rest/login", json={"emailOrLdapLoginId": email, "password": password})

    def list_users(self) -> list[dict]:
        data = self._call("GET", "/rest/users")
        return data["items"] if isinstance(data, dict) else data

    def invite(self, email: str) -> str:
        data = self._call("POST", "/rest/invitations", json=[{"email": email, "role": "global:member"}])
        result = data[0]
        if result.get("error"):
            raise N8nError(f"Invitation for {email} failed: {result['error']}")
        query = urlparse(result["user"]["inviteAcceptUrl"]).query
        return parse_qs(query)["token"][0]

    def accept_invitation(self, token: str, first_name: str, last_name: str, password: str) -> str:
        body = {"token": token, "firstName": first_name, "lastName": last_name, "password": password}
        return self._call("POST", "/rest/invitations/accept", json=body)["id"]

    def delete_user(self, user_id: str) -> None:
        self._call("DELETE", f"/rest/users/{user_id}")

    def list_credentials(self) -> list[dict]:
        return self._call("GET", "/rest/credentials")

    def create_credential(self, name: str, type_: str, data: dict) -> str:
        return self._call("POST", "/rest/credentials", json={"name": name, "type": type_, "data": data})["id"]

    def delete_credential(self, credential_id: str) -> None:
        self._call("DELETE", f"/rest/credentials/{credential_id}")

    def list_workflows(self) -> list[dict]:
        return self._call("GET", "/rest/workflows")

    def create_workflow(self, workflow: dict) -> str:
        return self._call("POST", "/rest/workflows", json=workflow)["id"]

    def delete_workflow(self, workflow_id: str) -> None:
        self._call("POST", f"/rest/workflows/{workflow_id}/archive")
        self._call("DELETE", f"/rest/workflows/{workflow_id}")
```

- [ ] **Step 4: Run the tests**

Run: `docker compose run --rm --no-deps --build provisioner pytest -q`
Expected: `14 passed`

- [ ] **Step 5: Commit**

```bash
git add provisioner
git commit -m "feat(provisioner): n8n REST client"
```

---

### Task 5: LiteLLM and Qdrant clients

**Files:**
- Create: `provisioner/lab/litellm.py`, `provisioner/lab/qdrant.py`, `provisioner/tests/test_litellm.py`, `provisioner/tests/test_qdrant.py`

- [ ] **Step 1: Write the failing test `provisioner/tests/test_litellm.py`**

```python
import json

import httpx

from lab.litellm import LiteLLMClient


def make_client(handler):
    return LiteLLMClient("http://litellm", "sk-master", transport=httpx.MockTransport(handler))


def test_generate_key_uses_master_key_and_alias():
    def handler(request):
        assert request.url.path == "/key/generate"
        assert request.headers["authorization"] == "Bearer sk-master"
        assert json.loads(request.content)["key_alias"] == "student01"
        return httpx.Response(200, json={"key": "sk-student"})

    assert make_client(handler).generate_key("student01") == "sk-student"


def test_key_is_valid_false_on_error_status():
    def handler(request):
        assert request.url.params["key"] == "sk-x"
        return httpx.Response(404, json={"error": "not found"})

    assert make_client(handler).key_is_valid("sk-x") is False


def test_embed_and_chat_use_given_api_key():
    def handler(request):
        assert request.headers["authorization"] == "Bearer sk-user"
        if request.url.path == "/v1/embeddings":
            return httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2]}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": "pong"}}]})

    client = make_client(handler)
    assert client.embed("sk-user", "embed-bge-m3", "hallo") == [0.1, 0.2]
    assert client.chat("sk-user", "some-model", "ping") == "pong"


def test_list_models_returns_ids():
    def handler(request):
        return httpx.Response(200, json={"data": [{"id": "embed-bge-m3"}, {"id": "gpt-x"}]})

    assert make_client(handler).list_models() == ["embed-bge-m3", "gpt-x"]


def test_chat_models_excludes_embedding_aliases():
    def handler(request):
        return httpx.Response(200, json={"data": [{"id": "embed-bge-m3"}, {"id": "gpt-x"}]})

    assert make_client(handler).chat_models(("embed-bge-m3",)) == ["gpt-x"]
```

- [ ] **Step 2: Write the failing test `provisioner/tests/test_qdrant.py`**

```python
import httpx

from lab.qdrant import QdrantClient


def test_delete_collection_ignores_missing():
    def handler(request):
        assert request.headers["api-key"] == "qk"
        assert request.url.path == "/collections/student01"
        return httpx.Response(404, json={"status": {"error": "Not found"}})

    QdrantClient("http://q", "qk", transport=httpx.MockTransport(handler)).delete_collection("student01")


def test_is_ready_checks_collections_with_key():
    def handler(request):
        return httpx.Response(200 if request.headers.get("api-key") == "qk" else 401, json={})

    assert QdrantClient("http://q", "qk", transport=httpx.MockTransport(handler)).is_ready() is True
    assert QdrantClient("http://q", "bad", transport=httpx.MockTransport(handler)).is_ready() is False
```

- [ ] **Step 3: Run them to make sure they fail**

Run: `docker compose run --rm --no-deps --build provisioner pytest -q tests/test_litellm.py tests/test_qdrant.py`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 4: Implement `provisioner/lab/litellm.py`**

```python
"""Client for the LiteLLM proxy: virtual keys (admin) and chat/embedding calls (per user key)."""
import httpx


class LiteLLMError(RuntimeError):
    pass


class LiteLLMClient:
    def __init__(self, base_url: str, master_key: str, transport: httpx.BaseTransport | None = None):
        self._master_key = master_key
        self._http = httpx.Client(base_url=base_url, transport=transport, timeout=120)

    def _call(self, method: str, path: str, api_key: str | None = None, **kwargs) -> dict:
        headers = {"Authorization": f"Bearer {api_key or self._master_key}"}
        response = self._http.request(method, path, headers=headers, **kwargs)
        if response.status_code >= 400:
            raise LiteLLMError(f"{method} {path} -> {response.status_code}: {response.text[:300]}")
        return response.json()

    def is_ready(self) -> bool:
        try:
            return self._http.get("/health/liveliness").status_code == 200
        except httpx.HTTPError:
            return False

    def generate_key(self, alias: str) -> str:
        return self._call("POST", "/key/generate", json={"key_alias": alias, "metadata": {"lab": True}})["key"]

    def key_is_valid(self, key: str) -> bool:
        try:
            self._call("GET", "/key/info", params={"key": key})
            return True
        except LiteLLMError:
            return False

    def delete_keys(self, keys: list[str]) -> None:
        if keys:
            self._call("POST", "/key/delete", json={"keys": keys})

    def list_models(self, api_key: str | None = None) -> list[str]:
        return [model["id"] for model in self._call("GET", "/v1/models", api_key)["data"]]

    def chat_models(self, embed_models: tuple[str, ...]) -> list[str]:
        return [model for model in self.list_models() if model not in embed_models]

    def embed(self, api_key: str, model: str, text: str) -> list[float]:
        body = {"model": model, "input": text}
        return self._call("POST", "/v1/embeddings", api_key, json=body)["data"][0]["embedding"]

    def chat(self, api_key: str, model: str, prompt: str) -> str:
        body = {"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": 20}
        return self._call("POST", "/v1/chat/completions", api_key, json=body)["choices"][0]["message"]["content"]
```

- [ ] **Step 5: Implement `provisioner/lab/qdrant.py`**

```python
"""Minimal Qdrant client. Collections are created by n8n's Qdrant node on first insert
(with the vector size of the chosen embedding model), so we only check and delete."""
import httpx


class QdrantClient:
    def __init__(self, base_url: str, api_key: str, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(base_url=base_url, transport=transport, timeout=30, headers={"api-key": api_key})

    def is_ready(self) -> bool:
        try:
            return self._http.get("/collections").status_code == 200
        except httpx.HTTPError:
            return False

    def delete_collection(self, name: str) -> None:
        response = self._http.delete(f"/collections/{name}")
        if response.status_code not in (200, 404):
            raise RuntimeError(f"Deleting collection {name} failed: {response.status_code} {response.text[:200]}")
```

- [ ] **Step 6: Run the tests**

Run: `docker compose run --rm --no-deps --build provisioner pytest -q`
Expected: `21 passed`

- [ ] **Step 7: Commit**

```bash
git add provisioner
git commit -m "feat(provisioner): LiteLLM and Qdrant clients"
```

---

### Task 6: Workflow templates and the connection-test workflow

**Files:**
- Create: `provisioner/lab/templates.py`, `provisioner/tests/test_templates.py`, `workflows/00-connection-test.json`

Templates are n8n workflow JSON files with placeholders that are replaced per account:
`__LAB_AI_CRED_ID__`, `__VECTOR_DB_CRED_ID__`, `__COLLECTION__`, `__ACCOUNT__`.

- [ ] **Step 1: Write the failing test `provisioner/tests/test_templates.py`**

```python
import json

import pytest

from lab.templates import TemplateError, load_templates, render

TEMPLATE = json.dumps({
    "name": "Demo",
    "id": "drop-me",
    "active": False,
    "nodes": [{"name": "Q", "parameters": {"collection": "__COLLECTION__"},
               "credentials": {"openAiApi": {"id": "__LAB_AI_CRED_ID__", "name": "Lab AI"}}}],
    "connections": {},
    "settings": {},
})


def test_render_replaces_placeholders_and_keeps_only_api_fields():
    wf = render(TEMPLATE, {"__COLLECTION__": "student03", "__LAB_AI_CRED_ID__": "c1"})
    assert set(wf) == {"name", "nodes", "connections", "settings"}
    assert wf["nodes"][0]["parameters"]["collection"] == "student03"
    assert wf["nodes"][0]["credentials"]["openAiApi"]["id"] == "c1"


def test_render_fails_on_leftover_placeholder():
    with pytest.raises(TemplateError, match="__LAB_AI_CRED_ID__"):
        render(TEMPLATE, {"__COLLECTION__": "x"})


def test_load_templates_sorted_by_filename(tmp_path):
    (tmp_path / "10-b.json").write_text("{}")
    (tmp_path / "00-a.json").write_text("{}")
    (tmp_path / "notes.txt").write_text("ignored")
    assert [name for name, _ in load_templates(tmp_path)] == ["00-a.json", "10-b.json"]


def test_shipped_connection_test_template_renders():
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "workflows" / "00-connection-test.json"
    if not path.exists():  # inside the container, workflows/ is mounted at /workflows
        path = Path("/workflows/00-connection-test.json")
    values = {"__LAB_AI_CRED_ID__": "c1", "__VECTOR_DB_CRED_ID__": "c2", "__COLLECTION__": "s", "__ACCOUNT__": "s"}
    wf = render(path.read_text(), values)
    assert wf["name"] == "00 Connection test"
```

- [ ] **Step 2: Run it to make sure it fails**

Run: `docker compose run --rm --no-deps --build provisioner pytest -q tests/test_templates.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'lab.templates'`

- [ ] **Step 3: Implement `provisioner/lab/templates.py`**

```python
"""Per-account rendering of n8n workflow templates stored in workflows/*.json."""
import json
import re
from pathlib import Path

API_FIELDS = ("name", "nodes", "connections", "settings")
_PLACEHOLDER = re.compile(r"__[A-Z_]+__")


class TemplateError(RuntimeError):
    pass


def load_templates(directory: Path) -> list[tuple[str, str]]:
    return [(path.name, path.read_text()) for path in sorted(Path(directory).glob("*.json"))]


def render(template: str, values: dict[str, str]) -> dict:
    for placeholder, value in values.items():
        template = template.replace(placeholder, value)
    leftover = sorted(set(_PLACEHOLDER.findall(template)))
    if leftover:
        raise TemplateError(f"Unreplaced placeholders: {', '.join(leftover)}")
    workflow = json.loads(template)
    return {field: workflow[field] for field in API_FIELDS if field in workflow}
```

- [ ] **Step 4: Create `workflows/00-connection-test.json`**

It has a manual trigger, then one HTTP request each to LiteLLM embeddings, the LiteLLM model list, and Qdrant. The calls go through the account's own credentials, so a tutor can click "Test workflow" on test day and see all three succeed.

```json
{
  "name": "00 Connection test",
  "nodes": [
    {
      "id": "c0a1e3f0-0000-4000-8000-000000000001",
      "name": "Start",
      "type": "n8n-nodes-base.manualTrigger",
      "typeVersion": 1,
      "position": [0, 0],
      "parameters": {}
    },
    {
      "id": "c0a1e3f0-0000-4000-8000-000000000002",
      "name": "Embedding via Lab AI",
      "type": "n8n-nodes-base.httpRequest",
      "typeVersion": 4.2,
      "position": [260, -160],
      "parameters": {
        "method": "POST",
        "url": "http://litellm:4000/v1/embeddings",
        "authentication": "predefinedCredentialType",
        "nodeCredentialType": "openAiApi",
        "sendBody": true,
        "specifyBody": "json",
        "jsonBody": "{\"model\": \"embed-bge-m3\", \"input\": \"Verbindungstest\"}",
        "options": {}
      },
      "credentials": { "openAiApi": { "id": "__LAB_AI_CRED_ID__", "name": "Lab AI" } }
    },
    {
      "id": "c0a1e3f0-0000-4000-8000-000000000003",
      "name": "Models via Lab AI",
      "type": "n8n-nodes-base.httpRequest",
      "typeVersion": 4.2,
      "position": [260, 0],
      "parameters": {
        "url": "http://litellm:4000/v1/models",
        "authentication": "predefinedCredentialType",
        "nodeCredentialType": "openAiApi",
        "options": {}
      },
      "credentials": { "openAiApi": { "id": "__LAB_AI_CRED_ID__", "name": "Lab AI" } }
    },
    {
      "id": "c0a1e3f0-0000-4000-8000-000000000004",
      "name": "Vector DB",
      "type": "n8n-nodes-base.httpRequest",
      "typeVersion": 4.2,
      "position": [260, 160],
      "parameters": {
        "url": "http://qdrant:6333/collections",
        "authentication": "predefinedCredentialType",
        "nodeCredentialType": "qdrantApi",
        "options": {}
      },
      "credentials": { "qdrantApi": { "id": "__VECTOR_DB_CRED_ID__", "name": "Vector DB" } }
    },
    {
      "id": "c0a1e3f0-0000-4000-8000-000000000005",
      "name": "Note",
      "type": "n8n-nodes-base.stickyNote",
      "typeVersion": 1,
      "position": [-60, -380],
      "parameters": {
        "content": "## 🔌 Connection test (__ACCOUNT__)\nClick **Test workflow**. All three nodes on the right should turn green.\nIf one is red, tell your tutor which one.",
        "width": 420,
        "height": 180
      }
    }
  ],
  "connections": {
    "Start": {
      "main": [[
        { "node": "Embedding via Lab AI", "type": "main", "index": 0 },
        { "node": "Models via Lab AI", "type": "main", "index": 0 },
        { "node": "Vector DB", "type": "main", "index": 0 }
      ]]
    }
  },
  "settings": { "executionOrder": "v1" }
}
```

- [ ] **Step 5: Run the tests**

Run: `docker compose run --rm --no-deps --build provisioner pytest -q`
Expected: `25 passed`

- [ ] **Step 6: Commit**

```bash
git add provisioner workflows
git commit -m "feat(provisioner): workflow templates and connection-test workflow"
```

---

### Task 7: Provisioning orchestration (setup, reset, revoke)

**Files:**
- Create: `provisioner/lab/provision.py`, `provisioner/tests/fakes.py`, `provisioner/tests/test_provision.py`

Behaviour (spec §2.4, §2.5). **Revised after code review and live checks; the code on the branch is authoritative, and the code blocks below are the original first draft.**
- `setup()` is idempotent and **never deletes student work**. It ensures the owner exists, then for each account: the user, a valid LiteLLM key (saved immediately), both credentials, and all templates by workflow name. Each account logs in at most once per run (n8n allows 5 logins per minute per email).
- "Lab AI" and "Vector DB" are **PATCHed in place on every run** with the current key and URL, keeping the credential ids. That makes setup self-healing after a lost key, `revoke-keys` or a crash.
- A user is recreated only on a 401 with lost state (the stored `n8n_user_id` is missing or doesn't match), and this is logged loudly. A 401 with a matching id means the student changed their password: the account is skipped and reported, not deleted.
- Each account is processed independently. Failures are logged, the run continues, and `ProvisionError` lists the failed accounts at the end (exit code 1).
- `reset(names)` ensures a valid key, then wipes the named accounts (active and archived workflows, credentials, Qdrant collection) and re-provisions them. If login fails with 401, the user is recreated through the owner.
- `revoke_keys()` deletes all virtual keys in LiteLLM one at a time and clears them from state.

- [ ] **Step 1: Create the in-memory fakes `provisioner/tests/fakes.py`**

```python
"""In-memory stand-ins for the n8n, LiteLLM and Qdrant clients."""
import itertools

from lab.n8n import N8nError

_ids = itertools.count(1)


class FakeN8nServer:
    def __init__(self):
        self.owner = None  # (email, password)
        self.users = {}  # email -> {"id", "password", "isPending"}
        self.credentials = {}  # email -> {id: {"name", "type", "data"}}
        self.workflows = {}  # email -> {id: workflow}
        self.tokens = {}  # token -> email

    def client(self):
        return FakeN8nClient(self)


class FakeN8nClient:
    def __init__(self, server):
        self.s = server
        self.email = None

    def needs_owner_setup(self):
        return self.s.owner is None

    def setup_owner(self, email, password):
        self.s.owner = (email, password)

    def login(self, email, password):
        if self.s.owner == (email, password):
            self.email = email
            return
        user = self.s.users.get(email)
        if not user or user["isPending"] or user["password"] != password:
            raise N8nError("POST /rest/login -> 401")
        self.email = email

    def list_users(self):
        return [{"id": u["id"], "email": e, "isPending": u["isPending"]} for e, u in self.s.users.items()]

    def invite(self, email):
        self.s.users[email] = {"id": f"u{next(_ids)}", "password": None, "isPending": True}
        token = f"t{next(_ids)}"
        self.s.tokens[token] = email
        return token

    def accept_invitation(self, token, first_name, last_name, password):
        email = self.s.tokens.pop(token)
        self.s.users[email].update(password=password, isPending=False)
        return self.s.users[email]["id"]

    def delete_user(self, user_id):
        email = next(e for e, u in self.s.users.items() if u["id"] == user_id)
        del self.s.users[email]
        self.s.credentials.pop(email, None)
        self.s.workflows.pop(email, None)

    def list_credentials(self):
        return [{"id": i, "name": c["name"]} for i, c in self.s.credentials.get(self.email, {}).items()]

    def create_credential(self, name, type_, data):
        cid = f"c{next(_ids)}"
        self.s.credentials.setdefault(self.email, {})[cid] = {"name": name, "type": type_, "data": data}
        return cid

    def delete_credential(self, cid):
        del self.s.credentials[self.email][cid]

    def list_workflows(self):
        return [{"id": i, "name": w["name"]} for i, w in self.s.workflows.get(self.email, {}).items()]

    def create_workflow(self, workflow):
        wid = f"w{next(_ids)}"
        self.s.workflows.setdefault(self.email, {})[wid] = workflow
        return wid

    def delete_workflow(self, wid):
        del self.s.workflows[self.email][wid]


class FakeLiteLLM:
    def __init__(self):
        self.keys = {}  # key -> alias

    def generate_key(self, alias):
        key = f"sk-{alias}-{next(_ids)}"
        self.keys[key] = alias
        return key

    def key_is_valid(self, key):
        return key in self.keys

    def delete_keys(self, keys):
        for key in keys:
            self.keys.pop(key, None)


class FakeQdrant:
    def __init__(self):
        self.deleted = []

    def delete_collection(self, name):
        self.deleted.append(name)
```

- [ ] **Step 2: Write the failing test `provisioner/tests/test_provision.py`**

```python
import json
import random

import pytest

from lab.accounts import AccountStore
from lab.config import Settings
from lab.provision import CRED_LAB_AI, CRED_VECTOR_DB, Provisioner
from tests.fakes import FakeLiteLLM, FakeN8nServer, FakeQdrant

TEMPLATE = json.dumps({
    "name": "00 Connection test",
    "nodes": [{"credentials": {"openAiApi": {"id": "__LAB_AI_CRED_ID__"}, "qdrantApi": {"id": "__VECTOR_DB_CRED_ID__"}},
               "parameters": {"c": "__COLLECTION__", "a": "__ACCOUNT__"}}],
    "connections": {}, "settings": {},
})


@pytest.fixture
def env(tmp_path):
    settings = Settings.from_env({
        "LAB_HOST": "h", "LAB_OWNER_EMAIL": "owner@lab.local", "LAB_OWNER_PASSWORD": "Owner-1234",
        "LITELLM_MASTER_KEY": "sk-m", "QDRANT_API_KEY": "qk",
    })
    store = AccountStore.load(tmp_path / "accounts.json", "lab.local", random.Random(1))
    server, litellm, qdrant = FakeN8nServer(), FakeLiteLLM(), FakeQdrant()
    prov = Provisioner(settings, store, server.client, litellm, qdrant, [("00.json", TEMPLATE)], log=lambda m: None)
    return prov, server, litellm, qdrant, store


def creds_of(server, email):
    return {c["name"]: c for c in server.credentials[email].values()}


def test_setup_provisions_owner_users_keys_credentials_and_workflows(env):
    prov, server, litellm, _, store = env
    prov.setup()
    assert server.owner == ("owner@lab.local", "Owner-1234")
    assert len(server.users) == 10
    acc = store.get("student03")
    creds = creds_of(server, acc.email)
    assert creds[CRED_LAB_AI]["data"] == {"apiKey": acc.litellm_key, "url": "http://litellm:4000/v1"}
    assert creds[CRED_VECTOR_DB]["data"] == {"qdrantUrl": "http://qdrant:6333", "apiKey": "qk"}
    assert litellm.keys[acc.litellm_key] == "student03"
    (wf,) = server.workflows[acc.email].values()
    assert wf["nodes"][0]["parameters"] == {"c": "student03", "a": "student03"}
    lab_ai_id = next(i for i, c in server.credentials[acc.email].items() if c["name"] == CRED_LAB_AI)
    assert wf["nodes"][0]["credentials"]["openAiApi"]["id"] == lab_ai_id


def test_setup_is_idempotent_and_keeps_student_work(env):
    prov, server, litellm, _, store = env
    prov.setup()
    email = store.get("student01").email
    server.workflows[email]["mine"] = {"name": "My experiment"}
    prov.setup()
    assert len(server.users) == 10
    assert len(litellm.keys) == 10
    assert len(server.credentials[email]) == 2
    assert sorted(w["name"] for w in server.workflows[email].values()) == ["00 Connection test", "My experiment"]


def test_setup_recreates_user_whose_password_is_unknown(env):
    prov, server, _, _, store = env
    prov.setup()
    acc = store.get("student02")
    server.users[acc.email]["password"] = "something-else"
    prov.setup()
    assert server.users[acc.email]["password"] == acc.password


def test_setup_wipes_account_when_key_was_regenerated(env):
    prov, server, litellm, _, store = env
    prov.setup()
    acc = store.get("student04")
    old_key = acc.litellm_key
    server.workflows[acc.email]["mine"] = {"name": "My experiment"}
    litellm.keys.pop(old_key)
    prov.setup()
    assert acc.litellm_key != old_key
    assert creds_of(server, acc.email)[CRED_LAB_AI]["data"]["apiKey"] == acc.litellm_key
    assert [w["name"] for w in server.workflows[acc.email].values()] == ["00 Connection test"]


def test_reset_wipes_and_reprovisions_only_named_accounts(env):
    prov, server, _, qdrant, store = env
    prov.setup()
    s1, s2 = store.get("student01").email, store.get("student02").email
    server.workflows[s1]["mine"] = {"name": "My experiment"}
    server.workflows[s2]["mine"] = {"name": "My experiment"}
    prov.reset(["student01"])
    assert [w["name"] for w in server.workflows[s1].values()] == ["00 Connection test"]
    assert len(server.workflows[s2]) == 2
    assert qdrant.deleted == ["student01"]


def test_reset_rejects_unknown_account(env):
    prov, *_ = env
    with pytest.raises(KeyError):
        prov.reset(["nobody"])


def test_revoke_keys_deletes_all_and_clears_state(env):
    prov, _, litellm, _, store = env
    prov.setup()
    prov.revoke_keys()
    assert litellm.keys == {}
    assert all(acc.litellm_key is None for acc in store.accounts())
```

- [ ] **Step 3: Run it to make sure it fails**

Run: `docker compose run --rm --no-deps --build provisioner pytest -q tests/test_provision.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'lab.provision'`

- [ ] **Step 4: Implement `provisioner/lab/provision.py`**

```python
"""Brings n8n, LiteLLM and Qdrant into the state the lab needs (spec §2.4)."""
from typing import Callable

from .accounts import Account, AccountStore
from .config import Settings
from .n8n import N8nError
from .templates import render

CRED_LAB_AI = "Lab AI"
CRED_VECTOR_DB = "Vector DB"


class Provisioner:
    def __init__(self, settings: Settings, store: AccountStore, n8n_factory: Callable, litellm, qdrant,
                 templates: list[tuple[str, str]], log: Callable[[str], None] = print):
        self.settings = settings
        self.store = store
        self.n8n_factory = n8n_factory
        self.litellm = litellm
        self.qdrant = qdrant
        self.templates = templates
        self.log = log

    # ---- public commands

    def setup(self) -> None:
        owner = self._owner_session()
        users = {user["email"]: user for user in owner.list_users()}
        for acc in self.store.accounts():
            self._ensure_user(owner, users.get(acc.email), acc)
            key_changed = self._ensure_key(acc)
            self.store.save()
            session = self._session(acc)
            if key_changed:
                self.log(f"{acc.name}: new LiteLLM key, resetting account content")
                self._wipe(session, acc)
            self._ensure_content(session, acc)
            self.log(f"{acc.name}: ok")

    def reset(self, names: list[str]) -> None:
        accounts = [self.store.get(name) for name in names]  # KeyError on unknown names before touching anything
        for acc in accounts:
            session = self._session(acc)
            self._wipe(session, acc)
            self._ensure_content(session, acc)
            self.log(f"{acc.name}: reset")

    def revoke_keys(self) -> None:
        keys = [acc.litellm_key for acc in self.store.accounts() if acc.litellm_key]
        self.litellm.delete_keys(keys)
        for acc in self.store.accounts():
            acc.litellm_key = None
        self.store.save()
        self.log(f"Revoked {len(keys)} keys")

    # ---- steps

    def _owner_session(self):
        session = self.n8n_factory()
        if session.needs_owner_setup():
            session.setup_owner(self.settings.owner_email, self.settings.owner_password)
            self.log("n8n owner account created")
        session.login(self.settings.owner_email, self.settings.owner_password)
        return session

    def _session(self, acc: Account):
        session = self.n8n_factory()
        session.login(acc.email, acc.password)
        return session

    def _ensure_user(self, owner, existing: dict | None, acc: Account) -> None:
        if existing and not existing["isPending"]:
            try:
                self._session(acc)
                acc.n8n_user_id = existing["id"]
                return
            except N8nError:
                self.log(f"!! {acc.name}: stored password does not work (state file lost?) - recreating user")
        if existing:
            owner.delete_user(existing["id"])
        token = owner.invite(acc.email)
        first, last = acc.display_name
        acc.n8n_user_id = owner.accept_invitation(token, first, last, acc.password)
        self.log(f"{acc.name}: user created")

    def _ensure_key(self, acc: Account) -> bool:
        if acc.litellm_key and self.litellm.key_is_valid(acc.litellm_key):
            return False
        acc.litellm_key = self.litellm.generate_key(acc.name)
        return True

    def _ensure_content(self, session, acc: Account) -> None:
        creds = {c["name"]: c["id"] for c in session.list_credentials()}
        if CRED_LAB_AI not in creds:
            creds[CRED_LAB_AI] = session.create_credential(
                CRED_LAB_AI, "openAiApi", {"apiKey": acc.litellm_key, "url": f"{self.settings.litellm_url}/v1"})
        if CRED_VECTOR_DB not in creds:
            creds[CRED_VECTOR_DB] = session.create_credential(
                CRED_VECTOR_DB, "qdrantApi", {"qdrantUrl": self.settings.qdrant_url, "apiKey": self.settings.qdrant_api_key})

        values = {
            "__LAB_AI_CRED_ID__": creds[CRED_LAB_AI],
            "__VECTOR_DB_CRED_ID__": creds[CRED_VECTOR_DB],
            "__COLLECTION__": acc.collection,
            "__ACCOUNT__": acc.name,
        }
        existing = {wf["name"] for wf in session.list_workflows()}
        for _, template in self.templates:
            workflow = render(template, values)
            if workflow["name"] not in existing:
                session.create_workflow(workflow)

    def _wipe(self, session, acc: Account) -> None:
        for wf in session.list_workflows():
            session.delete_workflow(wf["id"])
        for cred in session.list_credentials():
            session.delete_credential(cred["id"])
        self.qdrant.delete_collection(acc.collection)
```

- [ ] **Step 5: Run the tests**

Run: `docker compose run --rm --no-deps --build provisioner pytest -q`
Expected: `32 passed`

- [ ] **Step 6: Commit**

```bash
git add provisioner
git commit -m "feat(provisioner): setup, reset and key revocation"
```

---

### Task 8: Stack, account and load checks

**Files:**
- Create: `provisioner/lab/checks.py`, `provisioner/tests/test_checks.py`

`run_checks` returns a list of `Result`s (spec §5 items 1–3; GPU checks are host-side in `check.sh`). `run_load` fires one embed + chat per account in parallel (spec §2.7).

- [ ] **Step 1: Write the failing test `provisioner/tests/test_checks.py`**

```python
import random

import pytest

from lab.accounts import AccountStore
from lab.checks import Result, format_results, run_checks, run_load
from lab.config import Settings
from lab.n8n import N8nError


class Stub:
    """Attribute bag whose methods return canned values or raise."""
    def __init__(self, **methods):
        for name, value in methods.items():
            setattr(self, name, value)


def ok(value=True):
    return lambda *a, **k: value


def boom(*a, **k):
    raise RuntimeError("down")


@pytest.fixture
def ctx(tmp_path):
    settings = Settings.from_env({"LAB_HOST": "h", "LAB_OWNER_EMAIL": "o", "LAB_OWNER_PASSWORD": "Owner-1234",
                                  "LITELLM_MASTER_KEY": "sk-m", "QDRANT_API_KEY": "qk",
                                  "LAB_EMBED_MODELS": "embed-a"})
    store = AccountStore.load(tmp_path / "a.json", "lab.local", random.Random(1))
    for acc in store.accounts():
        acc.litellm_key = f"sk-{acc.name}"
    return settings, store


def good_services():
    n8n = lambda: Stub(is_ready=ok(), login=ok(None),
                       list_credentials=ok([{"name": "Lab AI"}, {"name": "Vector DB"}]))
    litellm = Stub(is_ready=ok(), chat_models=ok(["gpt-x"]), embed=ok([0.1]), chat=ok("pong"))
    qdrant = Stub(is_ready=ok())
    http_get = lambda url: (200, '{"models":[{"name":"bge-m3:latest"},{"name":"nomic-embed-text:latest"}]}')
    return n8n, litellm, qdrant, http_get


def test_all_green(ctx):
    settings, store = ctx
    results = run_checks(settings, store, *good_services())
    assert all(r.ok for r in results), format_results(results)
    names = [r.name for r in results]
    assert "n8n ready" in names and "account student01" in names and "account tutor02" in names


def test_missing_ollama_model_and_failed_login_are_reported(ctx):
    settings, store = ctx
    n8n, litellm, qdrant, _ = good_services()
    http_get = lambda url: (200, '{"models":[{"name":"bge-m3:latest"}]}')
    calls = iter([Stub(is_ready=ok())] + [Stub(login=boom)] * 10)
    results = run_checks(settings, store, lambda: next(calls), litellm, qdrant, http_get)
    failed = {r.name: r.detail for r in results if not r.ok}
    assert "nomic-embed-text" in failed["ollama models"]
    assert "down" in failed["account student01"]


def test_no_chat_model_configured_fails(ctx):
    settings, store = ctx
    n8n, litellm, qdrant, http_get = good_services()
    litellm.chat_models = ok([])
    results = run_checks(settings, store, n8n, litellm, qdrant, http_get)
    assert not next(r for r in results if r.name == "chat via uni API").ok


def test_run_load_reports_each_account_and_summary(ctx):
    settings, store = ctx
    _, litellm, _, _ = good_services()
    results = run_load(settings, store, litellm)
    assert len(results) == 11
    assert results[-1].name == "load summary" and results[-1].ok


def test_format_results_marks_pass_and_fail():
    text = format_results([Result("a", True, "fine"), Result("b", False, "bad")])
    assert "PASS  a" in text and "FAIL  b" in text and "1 of 2 checks failed" in text
```

- [ ] **Step 2: Run it to make sure it fails**

Run: `docker compose run --rm --no-deps --build provisioner pytest -q tests/test_checks.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'lab.checks'`

- [ ] **Step 3: Implement `provisioner/lab/checks.py`**

```python
"""Checks run from inside the Docker network: services, models, every account, load."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable

from .accounts import AccountStore
from .config import Settings
from .provision import CRED_LAB_AI, CRED_VECTOR_DB

CHECK_TEXT = "Wie hoch ist das Taggeld für eine Dienstreise nach Wien?"


@dataclass
class Result:
    name: str
    ok: bool
    detail: str = ""


def _check(name: str, fn: Callable[[], str | None]) -> Result:
    try:
        return Result(name, True, fn() or "")
    except Exception as exc:  # every failure becomes a red line, never a crash
        return Result(name, False, str(exc))


def _expect(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def run_checks(settings: Settings, store: AccountStore, n8n_factory: Callable, litellm, qdrant,
               http_get: Callable[[str], tuple[int, str]]) -> list[Result]:
    results = [
        _check("n8n ready", lambda: _expect(n8n_factory().is_ready(), "not ready")),
        _check("litellm ready", lambda: _expect(litellm.is_ready(), "not ready")),
        _check("qdrant ready (with API key)", lambda: _expect(qdrant.is_ready(), "not reachable or key rejected")),
        _check("docling ready", lambda: _expect(http_get(f"{settings.docling_url}/health")[0] == 200, "not ready")),
        _check("ollama models", lambda: _ollama_models(settings, http_get)),
    ]
    master = settings.litellm_master_key
    for model in settings.embed_models:
        results.append(_check(f"embedding {model}", lambda m=model: f"dim={len(litellm.embed(master, m, CHECK_TEXT))}"))
    results.append(_check("chat via uni API", lambda: _chat(settings, litellm, master)))
    for acc in store.accounts():
        results.append(_check(f"account {acc.name}", lambda a=acc: _account(settings, n8n_factory, litellm, a)))
    return results


def _ollama_models(settings: Settings, http_get) -> str:
    status, body = http_get(f"{settings.ollama_url}/api/tags")
    _expect(status == 200, f"HTTP {status}")
    present = {model["name"].split(":")[0] for model in json.loads(body)["models"]}
    missing = [m for m in settings.ollama_models if m not in present]
    _expect(not missing, f"missing: {', '.join(missing)} (run setup.sh again)")
    return ", ".join(sorted(present))


def _chat(settings: Settings, litellm, api_key: str) -> str:
    models = litellm.chat_models(settings.embed_models)
    _expect(bool(models), "no chat model configured in litellm/config.yaml")
    answer = litellm.chat(api_key, models[0], "Antworte nur mit: ok")
    return f"{models[0]} answered {answer[:30]!r}"


def _account(settings: Settings, n8n_factory, litellm, acc) -> str:
    _expect(bool(acc.litellm_key), "no LiteLLM key (run setup.sh)")
    session = n8n_factory()
    session.login(acc.email, acc.password)
    names = {c["name"] for c in session.list_credentials()}
    missing = {CRED_LAB_AI, CRED_VECTOR_DB} - names
    _expect(not missing, f"missing credentials: {', '.join(sorted(missing))}")
    litellm.embed(acc.litellm_key, settings.embed_models[0], CHECK_TEXT)
    return "login, credentials, key ok"


def run_load(settings: Settings, store: AccountStore, litellm) -> list[Result]:
    model = litellm.chat_models(settings.embed_models)[0]

    def one(acc) -> Result:
        start = time.monotonic()
        try:
            litellm.embed(acc.litellm_key, settings.embed_models[0], CHECK_TEXT)
            litellm.chat(acc.litellm_key, model, "Antworte nur mit: ok")
            return Result(f"load {acc.name}", True, f"{time.monotonic() - start:.1f}s")
        except Exception as exc:
            return Result(f"load {acc.name}", False, str(exc))

    accounts = store.accounts()
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=len(accounts)) as pool:
        results = list(pool.map(one, accounts))
    total = time.monotonic() - started
    failed = sum(not r.ok for r in results)
    results.append(Result("load summary", failed == 0, f"{len(accounts)} parallel runs in {total:.1f}s, {failed} failed"))
    return results


def format_results(results: list[Result]) -> str:
    lines = [f"{'PASS' if r.ok else 'FAIL'}  {r.name}" + (f"  - {r.detail}" if r.detail else "") for r in results]
    failed = sum(not r.ok for r in results)
    lines.append("")
    lines.append("All checks passed." if not failed else f"{failed} of {len(results)} checks failed.")
    return "\n".join(lines)
```

- [ ] **Step 4: Run the tests**

Run: `docker compose run --rm --no-deps --build provisioner pytest -q`
Expected: `37 passed`

- [ ] **Step 5: Commit**

```bash
git add provisioner
git commit -m "feat(provisioner): stack, account and load checks"
```

---

### Task 9: QR access output and printable handouts

**Files:**
- Create: `provisioner/lab/access.py`, `provisioner/lab/handouts.py`, `provisioner/tests/test_access_handouts.py`

- [ ] **Step 1: Write the failing test `provisioner/tests/test_access_handouts.py`**

```python
import random

from lab.access import terminal_qr, write_png
from lab.accounts import AccountStore
from lab.handouts import render_handouts


def test_terminal_qr_is_multiline_block():
    text = terminal_qr("http://10.0.0.5/")
    assert text.count("\n") > 10


def test_write_png_creates_file(tmp_path):
    path = tmp_path / "access.png"
    write_png("http://10.0.0.5/", path)
    assert path.read_bytes()[:4] == b"\x89PNG"


def test_handouts_contain_every_account_with_password_and_url():
    store = AccountStore({}, "lab.local", random.Random(1))
    html = render_handouts("http://10.0.0.5/", store.accounts())
    for acc in store.accounts():
        assert acc.email in html and acc.password in html
    assert html.count("http://10.0.0.5/") >= 10
    assert html.count("<svg") == 10
```

- [ ] **Step 2: Run it to make sure it fails**

Run: `docker compose run --rm --no-deps --build provisioner pytest -q tests/test_access_handouts.py`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `provisioner/lab/access.py`**

```python
"""QR codes for the lab URL: one in the terminal, one as PNG for slides."""
import io
from pathlib import Path

import qrcode


def terminal_qr(url: str) -> str:
    qr = qrcode.QRCode(border=2)
    qr.add_data(url)
    out = io.StringIO()
    qr.print_ascii(out=out, invert=True)
    return out.getvalue()


def write_png(url: str, path: Path) -> None:
    qrcode.make(url, box_size=16, border=2).save(str(path))
```

- [ ] **Step 4: Implement `provisioner/lab/handouts.py`**

```python
"""Printable access cards: one per account, two columns per A4 page."""
from html import escape

import qrcode
import qrcode.image.svg

from .accounts import Account

_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>RAG Lab access cards</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 0; }}
  .grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8mm; padding: 10mm; }}
  .card {{ border: 1px dashed #888; padding: 6mm; display: flex; gap: 6mm; break-inside: avoid; }}
  .card svg {{ width: 32mm; height: 32mm; flex: none; }}
  h2 {{ margin: 0 0 3mm; font-size: 14pt; }}
  dl {{ margin: 0; display: grid; grid-template-columns: auto 1fr; gap: 1mm 3mm; font-size: 11pt; }}
  dt {{ color: #555; }} dd {{ margin: 0; font-family: ui-monospace, monospace; }}
</style></head><body><div class="grid">
{cards}
</div></body></html>
"""

_CARD = """<div class="card">{qr}<div><h2>RAG Lab · {name}</h2><dl>
<dt>URL</dt><dd>{url}</dd><dt>Email</dt><dd>{email}</dd><dt>Password</dt><dd>{password}</dd>
</dl></div></div>"""


def _svg_qr(url: str) -> str:
    image = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, border=1)
    svg = image.to_string(encoding="unicode")
    return svg[svg.index("<svg"):]  # drop the XML declaration so it can be inlined


def render_handouts(url: str, accounts: list[Account]) -> str:
    qr = _svg_qr(url)
    cards = "\n".join(
        _CARD.format(qr=qr, name=escape(acc.name), url=escape(url), email=escape(acc.email), password=escape(acc.password))
        for acc in accounts
    )
    return _PAGE.format(cards=cards)
```

- [ ] **Step 5: Run the tests**

Run: `docker compose run --rm --no-deps --build provisioner pytest -q`
Expected: `40 passed`

- [ ] **Step 6: Commit**

```bash
git add provisioner
git commit -m "feat(provisioner): QR access output and printable handouts"
```

---

### Task 10: CLI entry point

**Files:**
- Create: `provisioner/lab/__main__.py`, `provisioner/tests/test_cli.py`

- [ ] **Step 1: Write the failing test `provisioner/tests/test_cli.py`**

```python
import pytest

from lab.__main__ import build_parser


@pytest.mark.parametrize("argv, command", [
    (["setup"], "setup"),
    (["reset", "student01", "student02"], "reset"),
    (["reset", "--all"], "reset"),
    (["check", "--load"], "check"),
    (["access", "--url", "http://x/", "--png", "/state/access.png"], "access"),
    (["handouts"], "handouts"),
    (["revoke-keys"], "revoke-keys"),
])
def test_parser_accepts_commands(argv, command):
    assert build_parser().parse_args(argv).command == command


def test_reset_requires_names_or_all():
    args = build_parser().parse_args(["reset"])
    assert args.names == [] and args.all is False
```

- [ ] **Step 2: Run it to make sure it fails**

Run: `docker compose run --rm --no-deps --build provisioner pytest -q tests/test_cli.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'lab.__main__'`

- [ ] **Step 3: Implement `provisioner/lab/__main__.py`**

```python
"""CLI: python -m lab <setup|reset|check|access|handouts|revoke-keys>."""
import argparse
import sys
from pathlib import Path

import httpx

from .access import terminal_qr, write_png
from .accounts import ACCOUNT_NAMES, AccountStore
from .checks import format_results, run_checks, run_load
from .config import Settings
from .handouts import render_handouts
from .litellm import LiteLLMClient
from .n8n import N8nClient
from .provision import Provisioner
from .qdrant import QdrantClient
from .templates import load_templates


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lab")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("setup", help="create/repair owner, accounts, keys, credentials, workflows")
    reset = sub.add_parser("reset", help="restore accounts to their starting state")
    reset.add_argument("names", nargs="*", help=f"accounts, e.g. student03 (known: {', '.join(ACCOUNT_NAMES)})")
    reset.add_argument("--all", action="store_true", help="reset every account")
    check = sub.add_parser("check", help="check services and every account")
    check.add_argument("--load", action="store_true", help="also run 10 parallel embed+chat requests")
    access = sub.add_parser("access", help="print QR code for the lab URL")
    access.add_argument("--url", required=True)
    access.add_argument("--png", help="also write a PNG to this path")
    sub.add_parser("handouts", help="write printable access cards to the state dir")
    sub.add_parser("revoke-keys", help="delete all student LiteLLM keys")
    return parser


def _http_get(url: str) -> tuple[int, str]:
    response = httpx.get(url, timeout=30)
    return response.status_code, response.text


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "access":  # needs no services and no secrets
        print(terminal_qr(args.url))
        print(f"  {args.url}\n")
        if args.png:
            write_png(args.url, Path(args.png))
        return 0

    settings = Settings.from_env()
    store = AccountStore.load(Path(settings.state_dir) / "accounts.json", settings.email_domain)
    n8n_factory = lambda: N8nClient(settings.n8n_url)
    litellm = LiteLLMClient(settings.litellm_url, settings.litellm_master_key)
    qdrant = QdrantClient(settings.qdrant_url, settings.qdrant_api_key)

    if args.command == "handouts":
        path = Path(settings.state_dir) / "handouts.html"
        path.write_text(render_handouts(settings.public_url, store.accounts()))
        print(f"Wrote {path} - open it in a browser and print.")
        return 0

    if args.command == "check":
        results = run_checks(settings, store, n8n_factory, litellm, qdrant, _http_get)
        if args.load:
            results += run_load(settings, store, litellm)
        print(format_results(results))
        return 0 if all(r.ok for r in results) else 1

    provisioner = Provisioner(settings, store, n8n_factory, litellm, qdrant,
                              load_templates(Path(settings.workflows_dir)))
    if args.command == "setup":
        provisioner.setup()
    elif args.command == "reset":
        names = ACCOUNT_NAMES if args.all else args.names
        if not names:
            print("Name the accounts to reset (e.g. student03) or pass --all.", file=sys.stderr)
            return 2
        provisioner.reset(names)
    elif args.command == "revoke-keys":
        provisioner.revoke_keys()
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run the tests**

Run: `docker compose run --rm --no-deps --build provisioner pytest -q`
Expected: `48 passed`

- [ ] **Step 5: Commit**

```bash
git add provisioner
git commit -m "feat(provisioner): CLI entry point"
```

---

### Task 11: Compose stack, LiteLLM, Postgres and Caddy config

**Files:**
- Replace: `docker-compose.yml`
- Create: `compose.cpu.yml`, `compose.dev.yml`, `postgres/init-litellm-db.sh`, `litellm/config.yaml`, `litellm/config.dev.yaml`, `caddy/Caddyfile`

- [ ] **Step 1: Ask the instructor for the uni API details**

The following can't be guessed. Ask the user and write the answers down for Step 3:
- the university API base URL (OpenAI-compatible, e.g. `https://llm.example.ac.at/v1`)
- the exact model IDs to offer to students (e.g. 2–4 chat models)

If they aren't available yet, use the two example entries below and continue. Dev mode doesn't need them.

- [ ] **Step 2: Create `postgres/init-litellm-db.sh`** (runs once, when the volume is first created)

```sh
#!/bin/sh
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -c "CREATE DATABASE litellm;"
```

Then: `chmod +x postgres/init-litellm-db.sh`

- [ ] **Step 3: Create `litellm/config.yaml`**

```yaml
# LiteLLM routes every model the students see.
# Chat models: university API. Edit model_name (what students see) and model (openai/<uni model id>).
model_list:
  - model_name: uni-gpt
    litellm_params:
      model: openai/REPLACE-WITH-UNI-MODEL-ID
      api_base: os.environ/UNI_API_BASE
      api_key: os.environ/UNI_API_KEY
  - model_name: uni-claude
    litellm_params:
      model: openai/REPLACE-WITH-UNI-MODEL-ID
      api_base: os.environ/UNI_API_BASE
      api_key: os.environ/UNI_API_KEY

  # Embedding models: Ollama on the tower GPU. Names must match LAB_EMBED_MODELS in .env;
  # the "embed-" prefix also tells students at a glance which models are for embeddings.
  - model_name: embed-bge-m3
    litellm_params:
      model: ollama/bge-m3
      api_base: http://ollama:11434
    model_info:
      mode: embedding
  - model_name: embed-nomic
    litellm_params:
      model: ollama/nomic-embed-text
      api_base: http://ollama:11434
    model_info:
      mode: embedding

litellm_settings:
  drop_params: true

general_settings:
  master_key: os.environ/LITELLM_MASTER_KEY
  database_url: os.environ/DATABASE_URL
```

Replace the two `REPLACE-WITH-UNI-MODEL-ID` entries with the IDs from Step 1. `check.sh` fails with a clear message until they're valid, which is intended.

- [ ] **Step 4: Create `litellm/config.dev.yaml`** (same as above, but with a mock chat model instead of the uni API)

```yaml
# Dev mode: no university key needed. The chat model always returns a fixed answer.
model_list:
  - model_name: dev-mock-chat
    litellm_params:
      model: openai/dev-mock-chat
      api_key: not-needed
      mock_response: "Dies ist eine Testantwort aus dem Dev-Modus."
  - model_name: embed-bge-m3
    litellm_params:
      model: ollama/bge-m3
      api_base: http://ollama:11434
    model_info:
      mode: embedding
  - model_name: embed-nomic
    litellm_params:
      model: ollama/nomic-embed-text
      api_base: http://ollama:11434
    model_info:
      mode: embedding

litellm_settings:
  drop_params: true

general_settings:
  master_key: os.environ/LITELLM_MASTER_KEY
  database_url: os.environ/DATABASE_URL
```

- [ ] **Step 5: Create `caddy/Caddyfile`**

```
:80 {
	handle /lab-check* {
		reverse_proxy labcheck:8080
	}
	handle {
		reverse_proxy n8n:5678
	}
}
```

- [ ] **Step 6: Replace `docker-compose.yml`**

```yaml
name: rag-lab

services:
  caddy:
    image: caddy:${CADDY_VERSION}
    restart: unless-stopped
    ports:
      - "80:80"
    volumes:
      - ./caddy/Caddyfile:/etc/caddy/Caddyfile:ro
      - caddy-data:/data
    depends_on: [n8n, labcheck]

  postgres:
    image: postgres:${POSTGRES_VERSION}
    restart: unless-stopped
    environment:
      POSTGRES_USER: lab
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?run setup.sh}
      POSTGRES_DB: n8n
    volumes:
      - postgres-data:/var/lib/postgresql/data
      - ./postgres/init-litellm-db.sh:/docker-entrypoint-initdb.d/10-litellm.sh:ro
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U lab -d n8n"]
      interval: 5s
      retries: 20

  n8n:
    image: docker.n8n.io/n8nio/n8n:${N8N_VERSION}
    restart: unless-stopped
    depends_on:
      postgres: { condition: service_healthy }
    environment:
      DB_TYPE: postgresdb
      DB_POSTGRESDB_HOST: postgres
      DB_POSTGRESDB_DATABASE: n8n
      DB_POSTGRESDB_USER: lab
      DB_POSTGRESDB_PASSWORD: ${POSTGRES_PASSWORD}
      N8N_ENCRYPTION_KEY: ${N8N_ENCRYPTION_KEY:?run setup.sh}
      N8N_HOST: ${LAB_HOST:?run setup.sh or show-access.sh --apply}
      N8N_PROTOCOL: http
      N8N_PROXY_HOPS: "1"
      N8N_SECURE_COOKIE: "false"          # login over plain http on the local network
      WEBHOOK_URL: http://${LAB_HOST}/
      N8N_EDITOR_BASE_URL: http://${LAB_HOST}/
      N8N_PUSH_BACKEND: ${N8N_PUSH_BACKEND:-websocket}
      N8N_RESTRICT_FILE_ACCESS_TO: /lab/docs
      N8N_DIAGNOSTICS_ENABLED: "false"
      N8N_PERSONALIZATION_ENABLED: "false"
      N8N_VERSION_NOTIFICATIONS_ENABLED: "false"
      GENERIC_TIMEZONE: Europe/Vienna
      TZ: Europe/Vienna
    volumes:
      - n8n-data:/home/node/.n8n
      - ./lab/docs:/lab/docs:ro

  litellm:
    image: ${LITELLM_IMAGE}
    restart: unless-stopped
    command: ["--config", "/app/config.yaml", "--port", "4000"]
    depends_on:
      postgres: { condition: service_healthy }
    environment:
      LITELLM_MASTER_KEY: ${LITELLM_MASTER_KEY:?run setup.sh}
      DATABASE_URL: postgresql://lab:${POSTGRES_PASSWORD}@postgres:5432/litellm
      UNI_API_BASE: ${UNI_API_BASE:-}
      UNI_API_KEY: ${UNI_API_KEY:-}
    volumes:
      - ./litellm/config.yaml:/app/config.yaml:ro

  ollama:
    image: ollama/ollama:${OLLAMA_VERSION}
    restart: unless-stopped
    environment:
      OLLAMA_KEEP_ALIVE: 24h
      OLLAMA_NUM_PARALLEL: "10"
    volumes:
      - ollama-data:/root/.ollama
    deploy:
      resources:
        reservations:
          devices:
            - { driver: nvidia, device_ids: ["0"], capabilities: [gpu] }

  qdrant:
    image: qdrant/qdrant:${QDRANT_VERSION}
    restart: unless-stopped
    ports:
      - "6333:6333"                       # dashboard for the instructor: http://<tower>:6333/dashboard
    environment:
      QDRANT__SERVICE__API_KEY: ${QDRANT_API_KEY:?run setup.sh}
    volumes:
      - qdrant-data:/qdrant/storage

  docling:
    image: ${DOCLING_IMAGE}
    restart: unless-stopped
    deploy:
      resources:
        reservations:
          devices:
            - { driver: nvidia, device_ids: ["1"], capabilities: [gpu] }

  labcheck:
    build: ./labcheck
    restart: unless-stopped

  provisioner:
    build: ./provisioner
    profiles: ["tools"]
    env_file: .env
    environment:
      LAB_STATE_DIR: /state
      LAB_WORKFLOWS_DIR: /workflows
    volumes:
      - ./state:/state
      - ./workflows:/workflows:ro

volumes:
  caddy-data:
  postgres-data:
  n8n-data:
  ollama-data:
  qdrant-data:
```

- [ ] **Step 7: Create `compose.cpu.yml`**

```yaml
# Laptop fallback: no GPUs. Usage via LAB_MODE=cpu (scripts/lib.sh adds this file).
services:
  ollama:
    deploy: !reset {}
  docling:
    image: ${DOCLING_CPU_IMAGE}
    deploy: !reset {}
```

- [ ] **Step 8: Create `compose.dev.yml`**

```yaml
# Dev mode: mock chat model, no university key. Used together with compose.cpu.yml.
services:
  litellm:
    volumes:
      - ./litellm/config.dev.yaml:/app/config.yaml:ro
```

- [ ] **Step 9: Validate the compose files render**

```bash
cp .env.example /tmp/lab-env-test && sed -i 's/^LAB_HOST=$/LAB_HOST=127.0.0.1/; s/^\(N8N_ENCRYPTION_KEY\|POSTGRES_PASSWORD\|LITELLM_MASTER_KEY\|QDRANT_API_KEY\)=$/\1=x/' /tmp/lab-env-test
docker compose --env-file /tmp/lab-env-test config -q && echo GPU-OK
docker compose --env-file /tmp/lab-env-test -f docker-compose.yml -f compose.cpu.yml -f compose.dev.yml config | grep -A3 '^  docling:' | grep image
rm /tmp/lab-env-test
```
Expected: `GPU-OK`, then a line containing `docling-serve-cpu`.

(`provisioner` declares `env_file: .env`. If `config` complains that `.env` is missing, run `touch .env` first; `setup.sh` creates the real one.)

- [ ] **Step 10: Commit**

```bash
git add docker-compose.yml compose.cpu.yml compose.dev.yml postgres litellm caddy
git commit -m "feat: compose stack with LiteLLM, Postgres and Caddy config"
```

---

### Task 12: Browser network check page (`/lab-check`)

**Files:**
- Create: `labcheck/Dockerfile`, `labcheck/requirements.txt`, `labcheck/app.py`, `labcheck/static/index.html`, `labcheck/test_app.py`

- [ ] **Step 1: Create `labcheck/requirements.txt` and `labcheck/Dockerfile`**

```
aiohttp==3.12.15
pytest==8.4.2
```

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8080
CMD ["python", "app.py"]
```

- [ ] **Step 2: Write the failing test `labcheck/test_app.py`**

```python
import asyncio

from aiohttp.test_utils import TestClient, TestServer

from app import make_app


def run(coro_fn):
    async def wrapper():
        async with TestClient(TestServer(make_app())) as client:
            await coro_fn(client)
    asyncio.run(wrapper())


def test_index_served():
    async def check(client):
        resp = await client.get("/lab-check/")
        assert resp.status == 200
        assert "RAG Lab network check" in await resp.text()
    run(check)


def test_whoami_prefers_forwarded_for():
    async def check(client):
        resp = await client.get("/lab-check/whoami", headers={"X-Forwarded-For": "10.1.2.3, 172.18.0.2"})
        assert (await resp.json())["client_ip"] == "10.1.2.3"
    run(check)


def test_websocket_echo():
    async def check(client):
        ws = await client.ws_connect("/lab-check/ws")
        await ws.send_str("ping")
        assert (await ws.receive()).data == "ping"
        await ws.close()
    run(check)


def test_sse_sends_three_events():
    async def check(client):
        resp = await client.get("/lab-check/sse")
        assert resp.headers["Content-Type"].startswith("text/event-stream")
        assert (await resp.text()).count("data: tick") == 3
    run(check)
```

- [ ] **Step 3: Run it to make sure it fails**

Run: `docker build -q -t labcheck-test labcheck && docker run --rm labcheck-test pytest -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app'`

- [ ] **Step 4: Implement `labcheck/app.py`**

```python
"""Serves /lab-check: a page students' browsers open to test reachability,
WebSockets and server-sent events through whatever network sits in between."""
import asyncio
from pathlib import Path

from aiohttp import WSMsgType, web

PREFIX = "/lab-check"
STATIC = Path(__file__).parent / "static"


async def index(request: web.Request) -> web.FileResponse:
    return web.FileResponse(STATIC / "index.html")


async def redirect_to_index(request: web.Request) -> web.Response:
    raise web.HTTPFound(f"{PREFIX}/")


async def whoami(request: web.Request) -> web.Response:
    forwarded = request.headers.get("X-Forwarded-For", "")
    return web.json_response({"client_ip": forwarded.split(",")[0].strip() or request.remote})


async def ws_echo(request: web.Request) -> web.WebSocketResponse:
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    async for msg in ws:
        if msg.type == WSMsgType.TEXT:
            await ws.send_str(msg.data)
    return ws


async def sse(request: web.Request) -> web.StreamResponse:
    response = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache"})
    await response.prepare(request)
    for i in range(3):
        await response.write(f"data: tick {i}\n\n".encode())
        await asyncio.sleep(0.2)
    await response.write_eof()
    return response


def make_app() -> web.Application:
    app = web.Application()
    app.router.add_get(PREFIX, redirect_to_index)
    app.router.add_get(f"{PREFIX}/", index)
    app.router.add_get(f"{PREFIX}/whoami", whoami)
    app.router.add_get(f"{PREFIX}/ws", ws_echo)
    app.router.add_get(f"{PREFIX}/sse", sse)
    return app


if __name__ == "__main__":
    web.run_app(make_app(), port=8080)
```

- [ ] **Step 5: Create `labcheck/static/index.html`**

```html
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RAG Lab network check</title>
<style>
  body { font-family: system-ui, sans-serif; max-width: 640px; margin: 2rem auto; padding: 0 1rem; }
  h1 { font-size: 1.4rem; }
  table { width: 100%; border-collapse: collapse; }
  td { padding: .5rem; border-bottom: 1px solid #ddd; }
  .pass { color: #0a7a2f; font-weight: 600; } .fail { color: #b00020; font-weight: 600; } .wait { color: #777; }
  #summary { margin-top: 1.5rem; padding: 1rem; border-radius: 8px; font-size: 1.1rem; }
  #summary.ok { background: #e3f6e8; } #summary.bad { background: #fde7ea; }
  code { background: #f2f2f2; padding: 0 .3rem; }
</style>
</head>
<body>
<h1>RAG Lab network check</h1>
<p>This page tests whether this computer can use the lab server. It runs by itself.</p>
<table id="results"></table>
<div id="summary" class="wait">Running…</div>
<script>
const base = location.origin + "/lab-check";
const rows = document.getElementById("results");

function row(name) {
  const tr = rows.insertRow();
  tr.insertCell().textContent = name;
  const cell = tr.insertCell();
  cell.className = "wait"; cell.textContent = "…";
  return (ok, detail) => { cell.className = ok ? "pass" : "fail"; cell.textContent = (ok ? "PASS " : "FAIL ") + (detail || ""); return ok; };
}

function timeout(ms) { return new Promise((_, reject) => setTimeout(() => reject(new Error("timeout")), ms)); }

async function test(name, fn) {
  const done = row(name);
  try { return done(true, await Promise.race([fn(), timeout(8000)])); }
  catch (e) { return done(false, e.message); }
}

const tests = [
  ["Server reachable", async () => (await (await fetch(base + "/whoami")).json()).client_ip
      .replace(/^/, "your IP: ")],
  ["Latency (10 requests)", async () => {
    const start = performance.now();
    for (let i = 0; i < 10; i++) await fetch(base + "/whoami", { cache: "no-store" });
    const ms = (performance.now() - start) / 10;
    if (ms > 300) throw new Error(ms.toFixed(0) + " ms average (slow)");
    return ms.toFixed(0) + " ms average";
  }],
  ["WebSocket", () => new Promise((resolve, reject) => {
    const ws = new WebSocket(base.replace(/^http/, "ws") + "/ws");
    ws.onopen = () => ws.send("ping");
    ws.onmessage = (e) => { ws.close(); e.data === "ping" ? resolve("echo ok") : reject(new Error("wrong echo")); };
    ws.onerror = () => reject(new Error("blocked"));
  })],
  ["Server-sent events", () => new Promise((resolve, reject) => {
    const es = new EventSource(base + "/sse"); let n = 0;
    es.onmessage = () => { if (++n === 3) { es.close(); resolve("3 events received"); } };
    es.onerror = () => { es.close(); n === 3 ? resolve("ok") : reject(new Error("stream broken after " + n)); };
  })],
  ["n8n ready", async () => {
    const r = await fetch(location.origin + "/healthz/readiness");
    if (!r.ok) throw new Error("HTTP " + r.status);
    return "ok";
  }],
];

(async () => {
  let failed = 0;
  for (const [name, fn] of tests) if (!(await test(name, fn))) failed++;
  const s = document.getElementById("summary");
  s.className = failed ? "bad" : "ok";
  s.textContent = failed
    ? failed + " check(s) failed. Show this page to the instructor."
    : "All good. Open " + location.origin + "/ to log in.";
})();
</script>
</body>
</html>
```

- [ ] **Step 6: Run the tests**

Run: `docker build -q -t labcheck-test labcheck && docker run --rm labcheck-test pytest -q`
Expected: `4 passed`

- [ ] **Step 7: Commit**

```bash
git add labcheck
git commit -m "feat: /lab-check browser network test page"
```

---

### Task 13: Shared bash helpers (`scripts/lib.sh`)

**Files:**
- Create: `scripts/lib.sh`, `tests/test_lib_sh.py`

These host-side tests run with the machine's own pytest (`python3 -m pytest tests`). On the tower, `sudo apt install python3-pytest` if needed. They're also fine to skip there.

- [ ] **Step 1: Write the failing test `tests/test_lib_sh.py`**

```python
"""Tests for scripts/lib.sh: run bash functions with stubbed commands on PATH."""
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def bash(script: str, tmp_path: Path, stubs: dict[str, str] | None = None, env_file: str = "") -> subprocess.CompletedProcess:
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    for name, body in (stubs or {}).items():
        stub = bindir / name
        stub.write_text(f"#!/usr/bin/env bash\n{body}\n")
        stub.chmod(0o755)
    (tmp_path / ".env").write_text(env_file)
    env = dict(os.environ, PATH=f"{bindir}:{os.environ['PATH']}", LAB_ROOT=str(tmp_path), NO_COLOR="1")
    return subprocess.run(["bash", "-c", f"source {ROOT}/scripts/lib.sh; {script}"],
                          capture_output=True, text=True, env=env)


def test_report_counts_and_exit_code(tmp_path):
    result = bash('pass "a"; warn "b" "hint"; fail "c" "why"; report_summary', tmp_path)
    assert result.returncode == 1
    assert "PASS  a" in result.stdout and "WARN  b" in result.stdout and "FAIL  c" in result.stdout
    assert "1 failed, 1 warnings, 1 passed" in result.stdout


def test_report_summary_zero_when_no_failures(tmp_path):
    assert bash('pass "a"; report_summary', tmp_path).returncode == 0


def test_lab_env_reads_value(tmp_path):
    result = bash("lab_env LAB_HOST", tmp_path, env_file="LAB_HOST=10.0.0.5\nOTHER=x\n")
    assert result.stdout.strip() == "10.0.0.5"


def test_set_env_value_replaces_and_appends(tmp_path):
    bash("set_env_value LAB_HOST 10.0.0.9; set_env_value NEW_KEY abc", tmp_path, env_file="LAB_HOST=1.1.1.1\n")
    content = (tmp_path / ".env").read_text()
    assert "LAB_HOST=10.0.0.9" in content and "1.1.1.1" not in content
    assert "NEW_KEY=abc" in content


def test_candidate_ips_skips_docker_and_loopback(tmp_path):
    ip_output = "\n".join([
        "1: lo    inet 127.0.0.1/8 scope host lo",
        "2: enp3s0    inet 10.20.30.40/24 brd 10.20.30.255 scope global dynamic enp3s0",
        "3: wlp4s0    inet 192.168.50.10/24 brd 192.168.50.255 scope global wlp4s0",
        "4: docker0    inet 172.17.0.1/16 scope global docker0",
        "5: br-1a2b3c    inet 172.18.0.1/16 scope global br-1a2b3c",
    ])
    result = bash("candidate_ips", tmp_path, stubs={"ip": f"cat <<'EOF'\n{ip_output}\nEOF"})
    assert result.stdout.split() == ["enp3s0", "10.20.30.40", "wlp4s0", "192.168.50.10"]


def test_compose_adds_override_files_per_mode(tmp_path):
    stubs = {"docker": 'echo "$@"'}
    gpu = bash("compose ps", tmp_path, stubs, env_file="LAB_MODE=gpu\n").stdout
    dev = bash("compose ps", tmp_path, stubs, env_file="LAB_MODE=dev\n").stdout
    assert "compose.cpu.yml" not in gpu
    assert "compose.cpu.yml" in dev and "compose.dev.yml" in dev
```

- [ ] **Step 2: Run it to make sure it fails**

Run: `python3 -m pytest -q tests/test_lib_sh.py`
Expected: FAIL (`scripts/lib.sh: No such file or directory`)

- [ ] **Step 3: Implement `scripts/lib.sh`**

```bash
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
  grep -E "^$1=" "$LAB_ROOT/.env" | tail -n1 | cut -d= -f2- || true
}

# Replace or append KEY=VALUE in .env.
set_env_value() {
  local key="$1" value="$2" file="$LAB_ROOT/.env"
  if grep -qE "^$key=" "$file" 2>/dev/null; then
    sed -i "s|^$key=.*|$key=$value|" "$file"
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
    *) die "Unknown LAB_MODE '$mode' in .env (use gpu, cpu or dev)" ;;
  esac
  docker compose --project-directory "$LAB_ROOT" "${files[@]}" "$@"
}

# Run the provisioner CLI: lab <command> [args]
lab() { compose run --rm provisioner python -m lab "$@"; }

# "<interface> <ipv4>" pairs that students could reach, skipping loopback and Docker bridges.
candidate_ips() {
  ip -4 -o addr show scope global 2>/dev/null \
    | awk '{ split($4, a, "/"); print $2, a[1] }' \
    | grep -vE '^(lo|docker[0-9]*|br-[^ ]+|veth[^ ]*|virbr[0-9]*) ' || true
}
```

Note: `candidate_ips` must still skip `lo` when the stubbed `ip` returns it despite `scope global`, which is why the `grep -v` covers `lo`.

- [ ] **Step 4: Run the tests**

Run: `python3 -m pytest -q tests/test_lib_sh.py`
Expected: `6 passed`

- [ ] **Step 5: Commit**

```bash
git add scripts/lib.sh tests/test_lib_sh.py
git commit -m "feat: shared bash helpers for lab scripts"
```

---

### Task 14: `setup.sh`

**Files:**
- Create: `setup.sh`

- [ ] **Step 1: Create `setup.sh`**

```bash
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
lab setup
lab handouts

section "Done"
echo "Instructor login:  $(lab_env LAB_OWNER_EMAIL) / $(lab_env LAB_OWNER_PASSWORD)"
echo "Access cards:      state/handouts.html (open in a browser, print)"
echo "Next:              ./check.sh   then   ./show-access.sh"
```

Then: `chmod +x setup.sh`

- [ ] **Step 2: Syntax check**

Run: `bash -n setup.sh && echo OK`
Expected: `OK`

(The full run is part of Task 18.)

- [ ] **Step 3: Commit**

```bash
git add setup.sh
git commit -m "feat: setup.sh brings the lab up in one command"
```

---

### Task 15: `check.sh`, `reset.sh`, `handouts.sh`, `revoke-keys.sh`

**Files:**
- Create: `check.sh`, `reset.sh`, `handouts.sh`, `revoke-keys.sh`

- [ ] **Step 1: Create `check.sh`**

```bash
#!/usr/bin/env bash
# Smoke test of the whole lab. Exit code 0 = ready for the lecture.
#   ./check.sh          services, models, all 10 accounts
#   ./check.sh --load   additionally 10 parallel embed+chat runs
set -uo pipefail
source "$(dirname "$0")/scripts/lib.sh"
cd "$LAB_ROOT"
MODE="$(lab_env LAB_MODE)"; MODE="${MODE:-gpu}"

section "Containers"
for svc in caddy postgres n8n litellm ollama qdrant docling labcheck; do
  state="$(compose ps --format '{{.State}}' "$svc" 2>/dev/null)"
  [[ "$state" == "running" ]] && pass "$svc running" || fail "$svc not running" "state: ${state:-missing}. Try: ./setup.sh"
done

section "GPUs"
if [[ "$MODE" == "gpu" ]]; then
  for svc in ollama docling; do
    gpu="$(compose exec -T "$svc" nvidia-smi -L 2>/dev/null | head -n1)"
    [[ -n "$gpu" ]] && pass "$svc sees $gpu" || fail "$svc sees no GPU" "Check NVIDIA Container Toolkit and device_ids in docker-compose.yml"
  done
  # Docling only uses the GPU if its PyTorch build supports the card (RTX 2080 = compute capability 7.5).
  if compose exec -T docling python -c "import torch,sys; sys.exit(0 if torch.cuda.is_available() else 1)" >/dev/null 2>&1; then
    pass "docling: PyTorch can use CUDA"
  else
    warn "docling: PyTorch cannot use CUDA" "Docling runs on CPU (slower). Set DOCLING_IMAGE to the -cu130 or -cpu image in .env if needed."
  fi
else
  info "skipped (LAB_MODE=$MODE)"
fi

section "Services and accounts (from inside the lab network)"
lab check "$@" && pass "provisioner checks" || fail "provisioner checks" "see FAIL lines above"

report_summary
```

- [ ] **Step 2: Create `reset.sh`**

```bash
#!/usr/bin/env bash
# Restore accounts to their starting state (deletes their workflows, credentials and vector index).
#   ./reset.sh student03            one account
#   ./reset.sh student01 tutor02    several
#   ./reset.sh --all                every account (e.g. before the next course run)
set -euo pipefail
source "$(dirname "$0")/scripts/lib.sh"
cd "$LAB_ROOT"

[[ $# -gt 0 ]] || die "Usage: ./reset.sh <account...> | --all"
read -r -p "This deletes all work in: $* . Continue? [y/N] " answer
[[ "$answer" =~ ^[yYjJ]$ ]] || { echo "Aborted."; exit 1; }
lab reset "$@"
```

- [ ] **Step 3: Create `handouts.sh`**

```bash
#!/usr/bin/env bash
# Regenerate the printable access cards (state/handouts.html), e.g. after LAB_HOST changed.
set -euo pipefail
source "$(dirname "$0")/scripts/lib.sh"
cd "$LAB_ROOT"
lab handouts
```

- [ ] **Step 4: Create `revoke-keys.sh`**

```bash
#!/usr/bin/env bash
# After the lecture: delete every student LiteLLM key. ./setup.sh creates new ones.
set -euo pipefail
source "$(dirname "$0")/scripts/lib.sh"
cd "$LAB_ROOT"
read -r -p "Revoke all student API keys? Students lose model access immediately. [y/N] " answer
[[ "$answer" =~ ^[yYjJ]$ ]] || { echo "Aborted."; exit 1; }
lab revoke-keys
```

- [ ] **Step 5: Make executable and syntax check**

```bash
chmod +x check.sh reset.sh handouts.sh revoke-keys.sh
for f in check.sh reset.sh handouts.sh revoke-keys.sh; do bash -n "$f" && echo "$f OK"; done
```
Expected: four `OK` lines.

- [ ] **Step 6: Commit**

```bash
git add check.sh reset.sh handouts.sh revoke-keys.sh
git commit -m "feat: check, reset, handouts and revoke-keys scripts"
```

---

### Task 16: `show-access.sh`

**Files:**
- Create: `show-access.sh`

Behaviour (spec §2.2, §2.5): list the tower's candidate IPs, choose one (`--ip`, or the one matching `LAB_HOST`, or the only candidate), print URL + QR, write `state/access.png`. `--apply` writes the chosen IP to `LAB_HOST`, recreates n8n (it bakes the URL into chat/webhook links) and regenerates handouts. `--mdns` additionally publishes `rag-lab.local` (needs `avahi-utils` and sudo).

- [ ] **Step 1: Create `show-access.sh`**

```bash
#!/usr/bin/env bash
# Show how students reach the lab: URL + big QR code (+ state/access.png for slides).
#   ./show-access.sh                     show current address
#   ./show-access.sh --ip 192.168.50.10  pick a specific interface address
#   ./show-access.sh --apply             also make n8n use this address (after the IP changed)
#   ./show-access.sh --mdns              also announce http://rag-lab.local (sudo)
set -euo pipefail
source "$(dirname "$0")/scripts/lib.sh"
cd "$LAB_ROOT"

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
```

Then: `chmod +x show-access.sh`

- [ ] **Step 2: Syntax check**

Run: `bash -n show-access.sh && echo OK`
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add show-access.sh
git commit -m "feat: show-access.sh prints URL and QR code, can re-point n8n"
```

---

### Task 17: `diagnose-network.sh`

**Files:**
- Create: `diagnose-network.sh`

Spec §2.7: PASS/WARN/FAIL report covering interfaces, internet route, local firewall, port 80, LAB_HOST match, mDNS, DNS/TLS/latency to the uni API, a real completion through LiteLLM, and containers/GPUs (delegated to `check.sh` at the end).

- [ ] **Step 1: Create `diagnose-network.sh`**

```bash
#!/usr/bin/env bash
# Network diagnostics for test day. Run on the tower, then open http://<tower>/lab-check on a room PC.
set -uo pipefail
source "$(dirname "$0")/scripts/lib.sh"
cd "$LAB_ROOT"
LAB_HOST="$(lab_env LAB_HOST)"
UNI_API_BASE="$(lab_env UNI_API_BASE)"

section "Network interfaces"
mapfile -t candidates < <(candidate_ips)
if [[ ${#candidates[@]} -eq 0 ]]; then
  fail "no usable IPv4 address" "Connect LAN cable or WiFi."
else
  for entry in "${candidates[@]}"; do pass "interface ${entry% *} has ${entry#* }"; done
fi
host_found=0
for entry in "${candidates[@]}"; do [[ "${entry#* }" == "$LAB_HOST" ]] && host_found=1; done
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
if command -v ufw >/dev/null && sudo -n ufw status 2>/dev/null | grep -q "Status: active"; then
  if sudo -n ufw status | grep -qE '^80(/tcp)?\s+ALLOW'; then
    pass "ufw active and allows port 80"
  else
    fail "ufw active but port 80 not allowed" "sudo ufw allow 80/tcp"
  fi
elif command -v ufw >/dev/null && ! sudo -n true 2>/dev/null; then
  warn "could not read ufw status (needs sudo)" "Run: sudo ./diagnose-network.sh"
else
  pass "ufw not active"
fi
# Docker publishes port 80 through its own iptables rules, so a closed INPUT chain does not block it.

section "Port 80 (Caddy)"
if ss -ltn 2>/dev/null | awk '{print $4}' | grep -qE '(^|:)80$'; then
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
  timing="$(curl -s -o /dev/null -w '%{http_code} %{time_appconnect} %{time_total}' --max-time 15 "$UNI_API_BASE/models" \
    -H "Authorization: Bearer $(lab_env UNI_API_KEY)" 2>/dev/null)"
  read -r status tls total <<< "$timing"
  if [[ "$status" == "200" ]]; then
    pass "uni API answers (TLS ${tls}s, total ${total}s)"
  elif [[ "$status" == "401" || "$status" == "403" ]]; then
    fail "uni API rejects the key (HTTP $status)" "Check UNI_API_KEY in .env"
  else
    fail "uni API not reachable (HTTP ${status:-none})" "Proxy/firewall on campus? Try: curl -v $UNI_API_BASE/models"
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
```

Then: `chmod +x diagnose-network.sh`

- [ ] **Step 2: Syntax check**

Run: `bash -n diagnose-network.sh && echo OK`
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add diagnose-network.sh
git commit -m "feat: diagnose-network.sh for test day"
```

---

### Task 18: End-to-end run on the dev machine

This task verifies everything against real containers in **dev mode** (CPU, mock chat model). That way it works on this machine without the uni key. Fix anything that fails here before moving on, and record any API surprises in the "Verified facts" section of this plan.

- [ ] **Step 1: Fresh dev setup**

```bash
./setup.sh --dev
```
Expected: ends with `== Done`. In `state/`, `accounts.json` and `handouts.html` exist. The output contains `student01: user created` … `tutor02: user created`.

- [ ] **Step 2: Full check incl. load**

```bash
./check.sh --load
```
Expected: no `FAIL` lines, `0 failed`. GPU section says `skipped (LAB_MODE=dev)`. `chat via uni API` passes with `dev-mock-chat`.

- [ ] **Step 3: Idempotency**

```bash
./setup.sh --dev 2>&1 | grep -E "user created|resetting" || echo "nothing recreated"
```
Expected: `nothing recreated`

- [ ] **Step 4: Manual browser check as a student**

Open `http://<LAB_HOST>/` and log in with `student01`'s card from `state/handouts.html`. Verify:
- Only `00 Connection test` is visible, plus the credentials "Lab AI" and "Vector DB".
- "Test workflow" → all three HTTP nodes green. The embedding node returns a vector; the models node lists `embed-bge-m3`, `embed-nomic`, `dev-mock-chat`.
- Log in as `student02` in a private window: student01's things are not visible.

- [ ] **Step 5: Reset**

In student01's account, create a workflow "scratch". Then:
```bash
./reset.sh student01   # answer y
```
Expected: `student01: reset`. After a browser reload, "scratch" is gone and `00 Connection test` is back. `student02` is unchanged.

- [ ] **Step 6: Network scripts**

```bash
./show-access.sh
./diagnose-network.sh
```
Expected: QR code printed, `state/access.png` exists. The diagnose report has no FAIL except possibly `ufw` (needs sudo) and the uni API (warns `UNI_API_BASE not set` in dev). Open `http://<LAB_HOST>/lab-check` in a browser: all 5 rows PASS.

- [ ] **Step 7: Recovery from a lost state file**

```bash
mv state/accounts.json state/accounts.json.bak
./setup.sh --dev | grep "recreating user" | head -3
```
Expected: `!! student01: stored password does not work (state file lost?) - recreating user` etc. Then `./check.sh` is green with the new passwords. Afterwards: `rm state/accounts.json.bak`.

- [ ] **Step 7b: Verify LiteLLM key edge cases live**

```bash
source <(grep -E '^LITELLM_MASTER_KEY=' .env)
docker compose -f docker-compose.yml -f compose.cpu.yml -f compose.dev.yml exec -T litellm \
  python -c "import urllib.request,urllib.error;r=urllib.request.Request('http://localhost:4000/key/info?key=sk-does-not-exist',headers={'Authorization':'Bearer $LITELLM_MASTER_KEY'})
try: print(urllib.request.urlopen(r).status)
except urllib.error.HTTPError as e: print(e.code)"
```
Expected: a status that `LiteLLMClient.key_is_valid` maps to False (400/401/404). If it's a different code, adjust `key_is_valid` and its test. Then run `./revoke-keys.sh` (answer y) followed by `./setup.sh --dev`. Expected: revocation succeeds. Setup issues new keys and updates each "Lab AI" credential in place, and **nothing is deleted**: a workflow you created in student01 before this step still exists. Finally, log in as student01 and run **00 Connection test** again. The embedding node must be green, which proves the PATCHed key really arrived (n8n redacts the key, so this is the only way to see it).

- [ ] **Step 7c: Verify healthchecks and the base64 embedding path**

```bash
docker compose -f docker-compose.yml -f compose.cpu.yml -f compose.dev.yml ps --format '{{.Service}} {{.Health}}'
```
Expected: n8n, postgres, litellm and docling show `healthy`. The docling healthcheck has not been verified in the image yet. If it is `unhealthy`, run `docker compose ... exec docling python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:5001/health').status)"` and fix the healthcheck. `./check.sh` must show PASS for `embedding embed-bge-m3 (base64, as n8n requests it)`.

- [ ] **Step 8: Run all unit tests once more**

```bash
docker compose run --rm --no-deps --build provisioner pytest -q
docker build -q -t labcheck-test labcheck && docker run --rm labcheck-test pytest -q
python3 -m pytest -q tests
```
Expected: `48 passed`, `4 passed`, `6 passed`.

- [ ] **Step 9: Commit fixes (if any)**

```bash
git add -A
git commit -m "fix: issues found in end-to-end dev run"
```

---

### Task 19: Instructor runbook (`README.md`)

**Files:**
- Create: `README.md`

- [ ] **Step 1: Create `README.md`**

````markdown
# RAG Lab

Pre-configured n8n RAG lab for a Business Informatics master course: one tower PC serves
10 isolated n8n accounts with ready-made access to the university LLMs, local embedding models
(GPU), a vector database and a document parser. Students only need a browser.

Design: `docs/superpowers/specs/2026-11-24-n8n-rag-lab-design.md`

## Requirements (tower)

Ubuntu LTS, Docker with Compose v2, NVIDIA driver + NVIDIA Container Toolkit, internet access.

## First-time setup

```bash
git clone <repo> rag-lab && cd rag-lab
cp .env.example .env          # then fill in UNI_API_BASE and UNI_API_KEY
nano litellm/config.yaml      # replace REPLACE-WITH-UNI-MODEL-ID with the uni model IDs
./setup.sh                    # takes a while the first time (images + models)
./check.sh                    # must end with "0 failed"
```

Access cards to print: `state/handouts.html`. Instructor login: printed by `setup.sh` (also in `.env`).

## Test day (days before the lecture, in the lecture room)

1. Connect the tower to the student LAN. `./show-access.sh --apply` (sets the current IP).
2. `./diagnose-network.sh`. Fix every FAIL (the hints say how).
3. On 2–3 room PCs and one phone: open `http://<tower-ip>/lab-check`. Every row must be green.
   - If **WebSocket** is red but **Server-sent events** is green: set `N8N_PUSH_BACKEND=sse` in `.env`,
     run `./setup.sh`, then test again.
4. Log in on a room PC as `tutor01`, open **00 Connection test**, click **Test workflow**. All nodes must turn green.
5. `./check.sh --load`. Note the load summary time.
6. Repeat 1–4 with **our own WiFi router** (fallback), see below.
7. `./reset.sh --all` so everyone starts clean. Then `./handouts.sh` and print the cards.

## Fallback: our own WiFi router

Connect the router's LAN port to the tower's second network port (or USB adapter). The tower keeps internet over
its other interface. Give the tower a fixed address in the router network, without a default gateway (so internet traffic
does not go there):

```bash
nmcli connection show                        # find the connection name of the router interface
sudo nmcli connection modify "<name>" ipv4.method manual ipv4.addresses 192.168.50.10/24 ipv4.never-default yes
sudo nmcli connection up "<name>"
./show-access.sh --ip 192.168.50.10 --apply
```

Pick an address outside the router's DHCP range (see the router admin page).

## Lecture day

| Situation | Command |
|---|---|
| Show URL + QR code | `./show-access.sh` |
| Tower IP changed | `./show-access.sh --apply` (then reprint/re-show the QR code) |
| A student broke their account | `./reset.sh student03` (or give them a tutor account) |
| Is everything OK? | `./check.sh` |
| Add a document "during the lecture" | `cp lab/docs-later/<file> lab/docs/` |

## After the lecture

`./revoke-keys.sh` (students lose model access). Before the next course run: `./setup.sh` (new keys) and `./reset.sh --all`.

## Laptop fallback / development

`./setup.sh --cpu` (no GPUs, real uni API) or `./setup.sh --dev` (no GPUs, mock chat model, no uni key needed).

## Tests

```bash
docker compose run --rm --no-deps --build provisioner pytest -q
docker build -q -t labcheck-test labcheck && docker run --rm labcheck-test pytest -q
python3 -m pytest -q tests
```
````

- [ ] **Step 2: Commit**

```bash
git add README.md
git commit -m "docs: instructor runbook"
```

---

## Spec coverage (self-review)

| Spec requirement | Task |
|---|---|
| §2.1 tower, browser-only students | 11, 14 |
| §2.2 LAN + own-router modes, static IP on tower, mDNS | 16, 19 |
| §2.3 seven services, Caddy :80, `N8N_SECURE_COOKIE`, push backend, read-only docs mount | 11 |
| §2.4 owner + 10 accounts, isolation, two credentials, collection per account, virtual keys | 3, 7 |
| §2.5 setup / reset / show-access / check / diagnose / handouts | 7, 9, 14–17 |
| §2.6 one repo, `.env`, CPU fallback | 1, 11, 14 |
| §2.7 diagnose script, `/lab-check` page, load test | 8, 12, 17 |
| §5 items 1–3 + load | 8, 15 (item 3 only for login, credentials and key; running ① and ② per account is deferred to sub-project 3, together with item 4) |
| §5 item 4 (answer-key regression) | **Sub-project 3** (needs documents + RAG workflows) |
| revoke keys after lecture | 7, 15 |

Deliberate deviations from the spec (noted for the spec's next revision):
- Qdrant collections are **not** created up front. n8n's Qdrant node creates them on first insert with the right vector size for the chosen embedding model (bge-m3 = 1024, nomic = 768). Pre-creating would fix the size and break switching models.
- Handouts are HTML (printed from the browser), not PDF.
- The load test reports the total time per account run (embed + chat), not per step.
- There is no separate budget limit on virtual keys, because the uni quota is very high (instructor decision).
