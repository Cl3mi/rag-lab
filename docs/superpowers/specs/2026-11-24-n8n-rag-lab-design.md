# n8n RAG Lab — Design Spec

**Date:** 2026-11-24
**Status:** Approved; implemented (sub-projects 1–3)

## 1. Purpose and context

A one-day, 4–5 hour hands-on lecture for master students in Business Informatics. Students
do **not** build a RAG system from scratch. They receive a **working, pre-built RAG pipeline in
n8n** and adjust, extend and break it to learn:

- how RAG works step by step (parse → clean → chunk → embed → store → retrieve → generate), and
- which **organisational problems** make RAG hard in real document bases: media breaks, data
  quality, corpus health, structured data, updated data.

Students have no technical background for setting up n8n themselves. The whole lab must
therefore run from a single, centrally prepared machine and be reachable through a browser.

Guiding principles: **comprehensible, accessible, hands-on.** Every setting lives in the node
where it takes effect, next to an English sticky note explaining what it does and what happens
when it is changed. No black boxes (no n8n "AI Agent" hiding retrieval).

### Out of scope

- Access rights / permission-aware retrieval (not discussed at all).
- A local chat LLM (the university API is the only chat-model source).
- HTTPS / public internet exposure. The lab runs on a local network for one day.
- Network-side configuration (fixed IPs, DNS entries, firewall rules on campus infrastructure).
  The organiser only has root on the tower itself.

### Sub-projects

The work splits into three sub-projects, implemented in this order:

1. **Infrastructure:** the Docker stack, provisioning, access, diagnostics.
2. **Document corpus:** 5 German files (4 PDFs + 1 Excel) for the fictional MCIT Consulting GmbH, plus the golden set.
3. **RAG workflows:** the n8n workflows with sticky notes and module slots, tested against the corpus.

## 2. Infrastructure

### 2.1 Host

- One tower PC at MCI with 2× NVIDIA RTX 2080 (8 GB each), Linux, Docker + NVIDIA Container
  Toolkit. Has internet access over LAN and WiFi.
- Students use any browser: room PCs (about 8) or their own laptops.

### 2.2 Network modes

| Mode | How students connect | Tower address |
|---|---|---|
| **Primary: campus LAN** | Room PCs / laptops on the student LAN | DHCP-assigned (may change). Shown by `show-access.sh`. mDNS `rag-lab.local` as a convenience. |
| **Fallback: own WiFi router** | Our router; students join its WiFi | Static IP set on the tower's interface to the router (e.g. `192.168.50.10`), configured with sudo on the tower. The tower keeps its internet uplink over the other interface. |

The tower needs internet in both modes **only** to reach the university LLM API.

### 2.3 Containers (`docker-compose.yml`)

| Service | Purpose | Exposed |
|---|---|---|
| `caddy` | Reverse proxy, port 80 → n8n. Also serves the client check page (§2.7). | `:80` |
| `n8n` | Workflow engine, multi-user (Community Edition) | via Caddy only |
| `postgres` | Database for n8n and LiteLLM | internal |
| `litellm` | Single OpenAI-compatible gateway: uni API (chat) + Ollama (embeddings). Issues per-account virtual keys. | internal (n8n only) |
| `ollama` | Embedding models on GPU 0: `bge-m3` (multilingual, default), `nomic-embed-text` (English-centric, for comparison) | internal |
| `qdrant` | Vector DB, one collection per account, API key enabled | `:6333` (dashboard, instructor) |
| `docling` | Docling Serve, PDF → Markdown with table structure and OCR, GPU 1 | internal |

Embedding models are exposed through LiteLLM as OpenAI-compatible models (`openai/<model>` → Ollama's `/v1`). n8n's embeddings node requests **base64** vectors by default, and only this route returns them correctly (verified live). `check.sh` tests both float and base64 responses.

Required n8n settings: `N8N_SECURE_COOKIE=false` (login over plain HTTP), Postgres backend,
`N8N_PUSH_BACKEND` chosen so the editor still works if campus proxies break WebSockets
(verified by the diagnostics in §2.7). The document folder `./lab/docs` is mounted read-only
into n8n at `/lab/docs`.

The university API key lives only in `.env` on the tower, never in git (`.env.example` is committed).

### 2.4 Accounts and credentials

- 1 owner account (instructor) + 10 member accounts: `student01`–`student08`, `tutor01`, `tutor02`, plus the hidden
  member `ragcheck` used only by `check.sh --rag` (not on handouts).
- Members see only their own workflows and credentials (Community Edition behaviour).
- Each member account is provisioned with exactly two credentials:
  - **"Lab AI"** (OpenAI-compatible, base URL = LiteLLM, the account's own virtual key). It serves both
    chat models (uni API) and embedding models (Ollama) through one credential.
  - **"Vector DB"** (Qdrant URL + API key).
- One Qdrant collection per account (`student01` …). The account's workflows are templated with it. Collections are created by n8n's Qdrant node on first insert, with the vector size of the chosen embedding model, so `setup.sh` does not pre-create them.
- Virtual keys exist to hide the real uni key and to revoke access after the lecture. The uni
  quota is very high, so budgets are set high and spending is not a concern.
- Credentials (usernames + passwords + URL) are printed on handout cards generated by a script.

### 2.5 Scripts

| Script | Function |
|---|---|
| `setup.sh` | Idempotent. Starts the stack, pulls all models (Ollama, Docling) in advance, creates the owner + 10 accounts, LiteLLM virtual keys, the per-account credentials, and imports the workflows per account. Re-running it never deletes student work. |
| `reset.sh [account]` | Restores one account (or all, or the hidden `ragcheck`) to its starting state: workflows, credentials, Data Table, collection. |
| `show-access.sh` | Detects the current tower IP(s), prints the URL and a large terminal QR code, writes `access.png` for slides. |
| `check.sh` | Smoke test of the stack (see §5); `--load` and `--rag` for load and RAG regression. |
| `diagnose-network.sh` | Network diagnostics on the tower (see §2.7). |
| `handouts.sh` | Generates a printable HTML page with the access cards, one per account. |

### 2.6 Distribution

Everything is one git repository. On any machine with Docker: clone → fill in `.env` → `./setup.sh`.
The same repo runs on a laptop without a GPU (CPU mode via a compose override) as a disaster
fallback. No network-side changes are needed in either mode.

### 2.7 Network diagnostics (test day, days before the lecture)

Goal: on the test day, find out within minutes whether the room's network is suitable,
and if it isn't, why.

**`diagnose-network.sh` (runs on the tower), prints a PASS/FAIL report:**
- Interfaces, IPs, default route; which interface goes to the internet.
- Local firewall state (nftables/iptables/ufw/firewalld) and whether port 80 is open and listening.
- mDNS (avahi) running and publishing `rag-lab.local`.
- Outbound: DNS resolution, TLS handshake and latency to the uni API, one real test completion through LiteLLM.
- Docker: all containers healthy, GPUs visible inside `ollama` and `docling`.

**Client check page `http://<tower>/lab-check` (served by Caddy, opened on a room PC / laptop):**
- Confirms basic HTTP reachability (the page loads at all).
- Tests WebSocket and server-sent events through any campus proxy (both are needed by the n8n editor).
- Measures round-trip latency.
- Checks that n8n answers behind Caddy (`/healthz/readiness`). The chat itself is exercised per account by `check.sh` and the "00 Connection test" workflow.
- Shows a clear green/red summary plus the client's own IP, to paste into a support request if needed.

**Load test (`check.sh --load`):** fires 10 parallel index + chat runs (one per account) and reports
duration per step, to confirm the GPUs and uni API keep up with the full class.

## 3. Document corpus

**Superseded by `2026-11-24-document-corpus-design.md`.** Summary: fictional **MCIT Consulting GmbH**
wants an "internal brain" over its knowledge base. Five German files in `lab/docs/`: four PDFs and one
Excel file across four domains (HR, travel expenses, IT, project lessons learned). One PDF is an old
version of another. Each file carries one real-world problem: boilerplate, tables (list in a cell, empty
cells), an outdated near-duplicate, a PDF from a different generator (hard line breaks, hyphenation),
and Excel structure. A 9-question golden set (`corpus/golden-set.yaml`) drives the evaluation in §4/§5.

§4 and §5 below are likewise superseded by the RAG workflows spec.

## 4. RAG workflows (per account)

**Superseded by `2026-11-24-rag-workflows-design.md`.** Summary: six workflows per account — 00 Connection test,
01 Index documents, 02 Chat, 03 Chunk inspector (published page), 04 Evaluate (golden set, four metrics: top-1 hit
rate, correctness, faithfulness via an LLM judge, context noise), 05 Results (published page backed by a per-account
n8n Data Table). The workflows start naive; fixes are deactivated nodes students switch on (`D`): Remove boilerplate,
Format fix, Rows as records, Use Docling, Score threshold, Strict prompt. The outdated 2023 document is excluded by
editing the file pattern, without a fix node.

## 5. Testing and acceptance

**Superseded by §11 of `2026-11-24-rag-workflows-design.md`.** `check.sh` must pass before the lecture. It verifies
containers, GPUs, services, models and every account; `check.sh --load` runs 10 parallel embed + chat requests;
`check.sh --rag` drives index + evaluate on the hidden `ragcheck` account in three states (naive, simple parser +
fixes, Docling) and fails on deterministic regressions (indexed files, context noise, top-1 hits, pages); LLM-dependent
checks only warn.

Operational fallbacks on lecture day:

| Failure | Response |
|---|---|
| A student breaks their account | `reset.sh studentXX` or switch to a tutor account |
| Campus LAN path fails | Switch to own router, run `show-access.sh` |
| Tower fails | Same repo on a laptop (CPU mode) |
