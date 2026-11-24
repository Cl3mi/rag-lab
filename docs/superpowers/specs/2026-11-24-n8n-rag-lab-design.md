# n8n RAG Lab — Design Spec

**Date:** 2026-11-24
**Status:** Approved in brainstorming, pending written-spec review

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
2. **Document corpus:** 5 + 1 German documents for the fictional company.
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

- 1 owner account (instructor) + 10 member accounts: `student01`–`student08`, `tutor01`, `tutor02`.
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
| `reset.sh [account]` | Restores one account (or all) to its starting state: workflows, credentials, collection. |
| `show-access.sh` | Detects the current tower IP(s), prints the URL and a large terminal QR code, writes `access.png` for slides. |
| `check.sh` | Smoke test of the stack (see §5). |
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

Fictional company **Alpen Logistik GmbH**. Documents are in **German**. Each is a PDF with body text,
headings, lists, 1–2 tables and one graphic (graphics are not indexed).

| # | Document | Built-in problem | Module |
|---|---|---|---|
| 1 | Reiserichtlinie v1 (travel policy) | Per-diem table; the approval rule "trips above €500 need department-head approval" exists **only** in a flowchart graphic | 1, 5 |
| 2 | Leistungs- und Preiskatalog (service and price catalogue) | Tariff table with merged headers that breaks under simple extraction; aggregation/comparison questions | 1, 4 |
| 3 | Onboarding-Handbuch (onboarding handbook) | Header/footer and confidentiality notice on every page; inconsistent terminology (Mitarbeiter / Mitarbeitende / Kolleg:innen) | 2 |
| 4 | IT-Sicherheitsrichtlinie 2021 (IT security policy) | Outdated: references a replaced system, no successor document | 3 |
| 5 | Quartalsbericht Q3 (Q3 report) | KPI table (aggregation); trend only visible in a chart | 4, 1 |
| 6 | Reiserichtlinie v2 (held back) | Changed per-diem rates and threshold; copied into `/lab/docs` during the lecture | 5 |

Cross-cutting traps:
- An identical "Über uns" paragraph in all five documents (duplicates crowd top-k; module 2).
- A deliberate **coverage gap**: no information on holiday entitlement ("Urlaubsanspruch"). A naive
  setup hallucinates an answer (module 3).

**Source format:** Markdown + SVG graphics in the repo, rendered to PDF by a script (with running
headers/footers) so content stays editable and reproducible. Output goes to `lab/docs/`; doc 6 goes to
`lab/docs-later/`.

**Answer key:** for each module, 2–3 German test questions, each with (a) the correct answer and
(b) the expected wrong answer from the naive setup. It doubles as the instructor's lecture guide and as
the acceptance test in §5.

## 4. RAG workflows (per account)

Workflow names, node names and sticky notes are in **English**. The chat answers in German.
Every adjustable node has a 🎛️ sticky note: *what this setting does, what to try, what you should observe.*

### ① Index documents
```
▶ Start → 📂 Read files (/lab/docs) → 📄 Parser [simple | docling]
  → 🔧 SLOT: Cleaning → 🏷️ SLOT: Metadata → ✂️ Chunking (splitter, size, overlap)
  → 🧮 Embedding (model) → 🗄️ Qdrant insert (own collection)
```

### ② Chat with documents
```
💬 Chat trigger → 🔧 SLOT: Query rewriting → 🔍 Retrieval (embedding model, top_k)
  → 🔧 SLOT: Filter / score threshold → 📝 Prompt + LLM (model, temperature, system prompt)
  → 💬 Answer + collapsible "📎 Sources" block listing every retrieved chunk (document, score, text)
```

### Helpers
- **③ Chunk inspector:** lists the chunks currently in the account's collection.
- **④ Reset index:** clears the account's collection.
- **⑤ Extension: table questions** (inactive at start, module 4): shows a structured-data route
  (reading the table directly) next to vector search.

### Module slots and initial (naive) state

| Slot / setting | Initial state | Module |
|---|---|---|
| Parser switch | `simple`: tables and graphics are lost | 1 Media breaks |
| Embedding model | `bge-m3`; `nomic-embed-text` available for comparison on German text | 1/3 |
| Cleaning | Pass-through, with commented examples (header/footer removal, deduplication, term normalisation) | 2 Data quality |
| Filter / threshold + system prompt | No threshold; naive prompt with no "say you don't know" instruction | 3 Corpus health |
| Metadata + re-index | No version/date metadata; re-indexing only appends | 5 Updates |
| Extension ⑤ | Inactive | 4 Structured data |

Deliberate teaching trap: the embedding model is set separately in ① and ②. If they don't match,
retrieval breaks, and a sticky note explains why.

### Module priority for the lecture
- **Core:** 1 Media breaks, 3 Corpus health, 5 Updates
- **Optional:** 2 Data quality, 4 Structured data

## 5. Testing and acceptance

`check.sh` must pass before the lecture. It verifies:
1. All containers running and services ready.
2. LiteLLM completes a chat request (uni API) and an embedding request (Ollama).
3. Each of the 10 accounts can log in, run ① and get an answer from ②.
4. **Answer-key regression:** in the naive state, every module's test questions fail in the expected
   way; with the reference fixes applied, they succeed. (Reference fix versions of the workflows are
   kept in the repo for the instructor.) Because LLM output varies, checks are primarily on
   **retrieval** (is the chunk containing the answer in the top-k sources?), backed by a keyword
   check on the answer (e.g. the correct per-diem amount appears). Each question runs 3× and must
   behave as expected every time.
5. `--load`: 10 parallel runs complete in acceptable time.

Operational fallbacks on lecture day:

| Failure | Response |
|---|---|
| A student breaks their account | `reset.sh studentXX` or switch to a tutor account |
| Campus LAN path fails | Switch to own router, run `show-access.sh` |
| Tower fails | Same repo on a laptop (CPU mode) |
