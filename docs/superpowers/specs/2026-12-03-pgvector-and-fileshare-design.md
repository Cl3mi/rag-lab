# pgvector replaces Qdrant, plus a self-hosted Nextcloud file share — design

Date: 2026-12-03 · Branch: `feat/pgvector-fileshare` · Status: approved by the instructor in chat

Two independent parts. **A** (pgvector) is built and verified live first; **B** (Nextcloud) is additive and
cannot break the RAG loop, so it follows.

## A. Vector store: Qdrant → Postgres + pgvector

### Goals
- One database engine for n8n, LiteLLM and the vectors; the `qdrant` service, its port and `QDRANT_*` env disappear.
- The teaching surface is unchanged: 01 chunks and stores, 02 retrieves top-5 with a similarity score, 03 shows what is
  stored, 04/05 measure. Hit rate (8/8 with the fixes) and boilerplate noise must come out the same.
- Students can look at the vectors with plain SQL; the instructor gets Adminer instead of the Qdrant dashboard.

### Image
`postgres:17-alpine` stays the base. Ready-made `pgvector/pgvector` images are Debian (glibc); moving an existing
data directory from alpine (musl) to glibc can corrupt text indexes through collation differences. So
`postgres/Dockerfile` builds pgvector from a pinned tag (`v0.8.0`) on top of `postgres:${POSTGRES_VERSION}` in a
multi-stage build; compose switches `postgres:` from `image:` to `build:`. The existing volume opens unchanged
(same major version).

`CREATE EXTENSION vector` cannot rely on `docker-entrypoint-initdb.d` (it only runs on an empty volume), so the
provisioner runs it idempotently on every `provision`.

### Data model
One table per account in the `n8n` database, named from the account (`vec_student01`), created by n8n's
**Postgres PGVector Store** node (`@n8n/n8n-nodes-langchain.vectorStorePGVector`, insert mode) with the node's default
columns (`id`, `embedding`, `text`, `metadata` jsonb). The langchain metadata (`source`, `loc.lines.from`) is stored
exactly as with Qdrant, so the page code keeps its field names.

Open point, settled by a spike before anything is built on it: how the node creates the `vector` column when the
embedding model (1024 dims bge-m3 vs 768 nomic) changes, and whether re-running 01 against an existing table of
another dimension fails clearly or silently. The existing "same model in 01 and 02" warning notes stay either way.

### Workflow changes
| Workflow | Qdrant today | pgvector |
|---|---|---|
| 00 connection test | HTTP GET `/collections` | Postgres node `SELECT 1` plus `SELECT extversion FROM pg_extension WHERE extname='vector'` |
| 01 Index | HTTP "Clear collection" + `Store in Qdrant` | Postgres node `DROP TABLE IF EXISTS`, then the PGVector Store node |
| 02 Chat | HTTP `Search` → `/points/search` | Postgres node `SELECT … ORDER BY embedding <=> $1 LIMIT 5`; `score = 1 - distance` |
| 03 Chunks | HTTP scroll | Postgres node `SELECT` shaped to `{result:{points:[{payload:{content,metadata}}]}}` |

`Retrieved chunks` (`retrieved-chunks.js`) and `chunks-page.js` consume the Qdrant response shape today; the
Postgres node output is mapped to that shape in a small Code node so the page code, Clippy tips and their tests
need no logic change. Sticky-note text that says "Qdrant" is reworded to "the vector database".

### Provisioner and checks
- `qdrant.py` is replaced by `vectordb.py`: a small psycopg client with `is_ready()` (extension present),
  `delete_collection(name)` (drop table) and `sources(name)` (distinct `metadata->>'source'`), the three methods
  `Provisioner` and `run_rag_check` already call.
- `Settings`: drop `qdrant_api_key`/`qdrant_url`; add `LAB_VECTOR_DSN` (default built from the existing `POSTGRES_*`).
- Credential `Vector DB` changes from `qdrantApi` to the n8n `postgres` credential type, still one shared credential.
- `check.sh` "qdrant ready (with API key)" becomes "pgvector ready (extension installed)".
- Isolation is unchanged in kind: all accounts share one credential, as with the Qdrant API key.

### Compose / ops
Remove `qdrant` service, `qdrant-data` volume, port 6333, `QDRANT_VERSION`, `QDRANT_API_KEY`. Add `adminer` bound to
`127.0.0.1` only (instructor view). `setup.sh`, `.env.example`, README and the architecture notes are updated.

### Verification
`./run-tests.sh` green (provisioner tests updated for the new client), then on the live stack `./reset.sh --all`
and `./check.sh --rag`: all three states pass, hit rate and noise match the Qdrant numbers.

### Out of scope
Migrating existing vectors (they are re-created by running 01; student data is disposable), HNSW/IVFFlat index
tuning (exact scan is fine at ~100 chunks per student).

## B. Self-hosted Nextcloud as the central file share

### Goals
Give every student the same read-only Excel/doc files from one central share through an n8n connector node,
the way a Google Drive connector would work, without internet or per-student logins.

### Design
- `nextcloud` service, database on the existing Postgres (a `nextcloud` database created like `litellm` in
  `postgres/init-litellm-db.sh`, plus an idempotent create on provision for existing volumes).
- Reachable through Caddy under its own path/host; `PUBLIC_HOST` behaviour is unchanged for the rest.
- The provisioner creates, idempotently, a read-only student user and a `Lab-Dateien` folder, and uploads the
  corpus files (including `Projekt-Wissensdatenbank.xlsx`) from `corpus/out`.
- One shared n8n **Nextcloud** credential (`nextCloudApi`, WebDAV) is created per account like the other shared
  credentials.
- New workflow `06 Read from share`: Nextcloud node lists/downloads the xlsx and feeds the existing
  `Read sheet → Rows as records → Sheet to text` chain, so it connects to 01's indexing.
- `N8N_RESTRICT_FILE_ACCESS_TO` is not touched; nothing is mounted from the share.

### Risks
RAM (~400–500 MB) and slow first start; Nextcloud first-run needs `occ` provisioning inside the container.
Mitigated by doing it from the provisioner and a healthcheck the dependent services wait on.

### Verification
Provisioner tests for the new idempotent steps, live run of `06`, and `check.sh` gains a "nextcloud share readable" check.

## Order and branching
A first, then B, each in its own commits on `feat/pgvector-fileshare`. Nothing is pushed or merged without explicit
confirmation. A live `reset --all` wipes student data and is only run with the instructor's go-ahead.
