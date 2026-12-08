# pgvector per-account isolation — addendum to the pgvector plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development. Supersedes the credential/DSN parts of `2026-12-03-pgvector.md` (Tasks 2, 3, 4 and 6 wrote them); the live-verification task of that plan (its Task 8) runs after this addendum.

**Why:** the final review found that every student's "Vector DB" credential was the Postgres superuser `lab`, the same login n8n uses for its own database. A student editing the SQL in the 02/03 Postgres node could read n8n's tables and LiteLLM's master key, or run `COPY … TO PROGRAM`. The instructor chose **one role per account**.

## Design

- A separate database `vectors` (name from `LAB_VECTOR_DB`, default `vectors`), created idempotently by the provisioner as superuser, with the `vector` extension installed there by the provisioner. Students never touch the `n8n` or `litellm` databases.
- Per account: role `vec_<account>` (LOGIN, NOSUPERUSER, NOCREATEDB, NOCREATEROLE, random password kept in `state/accounts.json` like the LiteLLM key), schema `<account>` owned by that role, and `ALTER ROLE … SET search_path = "<account>", public`. The n8n nodes use the unqualified table name `chunks`; it resolves into the account's own schema, so `__TABLE__` is now `chunks` for everyone and the SQL in 01/02/03 stays `"__TABLE__"`.
- `REVOKE CONNECT … FROM PUBLIC` on `vectors`, `n8n`, `litellm` (and `postgres`), then `GRANT CONNECT ON DATABASE vectors` to each account role. `REVOKE CREATE ON SCHEMA public FROM PUBLIC` in `vectors`. n8n and LiteLLM connect as the superuser `lab`, which bypasses CONNECT checks.
- Reset of an account: `DROP SCHEMA … CASCADE` (the table goes with it), then the provisioner recreates schema, role password and credential.
- `setup` prints a `!!` line when an account still has a Qdrant-era "Vector DB" credential (type is not `postgres`), telling the operator to run `./reset.sh <account>`.
- Known and accepted: Search/Read nodes turn any error (wrong password, dimension mismatch) into an empty state, as `neverError` did before. The 01/02 notes already warn about mixing embedding models.

Conventions, `pt`/`jt` helpers and the commit trailer are the same as in the main plan.

---

### Task 8a: Settings, Account and VectorDB for roles and schemas

**Files:** `provisioner/lab/config.py`, `accounts.py`, `vectordb.py`; tests `test_config.py`, `test_vectordb.py` (unit, update), `test_vectordb_integration.py` (new).

- [ ] **Step 1: tests first.**
  - `test_config.py`: `s.vector_dsn == "postgresql://lab:pg%20pw%2F1@postgres:5432/vectors"`, new `s.admin_dsn == "postgresql://lab:pg%20pw%2F1@postgres:5432/n8n"`, `s.vector_database == "vectors"` and an override test with `LAB_VECTOR_DB="v2"`.
  - `Account` (see `tests/test_accounts.py` for how accounts are built/persisted): `pg_role == "vec_student01"`, `schema == "student01"`, `table == "chunks"`; a new optional persisted field `pg_password` (default `None`) round-trips through `AccountStore.save()`/`load()` and an old `accounts.json` without the field still loads.
  - `test_vectordb.py` (FakeConn style as it exists): `VectorDB(dsn, admin_dsn, connect=…)`; `ensure_database()` creates `vectors` only when `pg_database` has no row, runs the `REVOKE CONNECT … FROM PUBLIC` statements for `vectors`, `n8n`, `litellm`, `postgres` (the names come from the constructor: `VectorDB(dsn, admin_dsn, database="vectors", protect=("n8n","litellm","postgres"))`), and revokes CREATE on `public` inside `vectors`; `ensure_extension()` runs against the vectors DSN; `ensure_account(schema, role, password)` creates the role if missing else `ALTER ROLE … PASSWORD`, grants CONNECT on the vectors DB, creates the schema `AUTHORIZATION` the role and sets the role's `search_path`; `delete_collection(schema)` runs `DROP SCHEMA IF EXISTS "<schema>" CASCADE`; `sources(schema)` uses `to_regclass('"<schema>".chunks')` and reads `"<schema>"."chunks"`; `is_ready()` still means the extension row exists in the vectors DB. Password and identifiers must be composed with `psycopg.sql` (`Identifier`, `Literal`); CREATE/ALTER ROLE cannot take server-side bound parameters.
  - `test_vectordb_integration.py`, skipped unless `LAB_TEST_PG_ADMIN_DSN` is set (an admin DSN to a throwaway superuser database): ensure_database + extension, `ensure_account` for two accounts (idempotent: run twice), then connect **as account 1** and assert: it can `CREATE TABLE chunks (id serial, text text, metadata jsonb, embedding vector(3))`, insert and run `ORDER BY embedding <=> '[1,2,3]'::vector`; the table landed in schema `s1`; it cannot read account 2's table (`s2.chunks`), cannot connect to the admin database nor `postgres`, cannot `CREATE ROLE`, cannot `COPY (SELECT 1) TO PROGRAM 'true'`, cannot `CREATE TABLE public.x`. Finally `delete_collection("s1")` removes the schema and `sources("s1") == set()`.
- [ ] **Step 2: run, confirm red.**
- [ ] **Step 3: implement.** `Settings`: add `vector_database` (`LAB_VECTOR_DB`, default `vectors`); `vector_dsn` now targets it, add `admin_dsn` (the old `pg_database`, default `n8n`). `Account`: `pg_password` field and the three properties (`table` becomes `"chunks"`; keep `collection` untouched). `VectorDB` as specified above; keep `VectorDBError` handling in `_run`; `CREATE DATABASE` needs autocommit (already used).
- [ ] **Step 4: real-database check.** Throwaway container from the built image, then the integration test:
```bash
docker run --rm -d --name pgv-iso -e POSTGRES_PASSWORD=x -p 127.0.0.1:55433:5432 rag-lab-postgres:17-alpine
until docker exec pgv-iso pg_isready -U postgres >/dev/null 2>&1; do sleep 1; done
docker build -q -t rag-lab-provisioner-test provisioner
docker run --rm --network host -e LAB_TEST_PG_ADMIN_DSN=postgresql://postgres:x@127.0.0.1:55433/postgres rag-lab-provisioner-test pytest -q tests/test_vectordb_integration.py
docker rm -f pgv-iso
```
  All isolation assertions must pass against real Postgres. If an assertion shows a real hole (for example the role can still connect to `postgres`), fix the SQL, do not weaken the test, and report it.
- [ ] **Step 5: commit** `feat(vectordb): per-account roles and schemas in a separate database`.

### Task 8b: Provisioner wiring, templates, stale-credential warning

**Files:** `provisioner/lab/provision.py`, `checks.py`, `__main__.py`; tests `fakes.py`, `test_provision.py`, `test_checks.py`, `test_templates.py`, `test_workflow_templates.py`.

- [ ] **Step 1: tests first.**
  - `FakeVectorDB`: records `ensure_database` / `ensure_extension` counts, `ensure_account` calls as `(schema, role, password)` and `deleted` schemas.
  - `test_provision.py`: `setup` creates a role password per account once and keeps it on a second run (same value, saved to the store); the "Vector DB" credential data is `{"host": "postgres", "port": 5432, "database": "vectors", "user": "vec_student03", "password": <acc.pg_password>, "ssl": "disable", "allowUnauthorizedCerts": False, "maxConnections": 10}`; the 00 test node parameter is `"t": "chunks"`; `reset(["student01"])` records `vectordb.deleted == ["student01"]` and calls `ensure_account` again for it; `setup` logs a line starting `!!` and containing `./reset.sh student0N` when an account's existing "Vector DB" credential has a type other than `postgres` (look at how the fake n8n returns credential types from `list_credentials`; extend the fake if it omits `type`).
  - `test_checks.py`: unchanged check name `pgvector ready (extension installed)`; `_rag_state` calls `vectordb.sources(acc.schema)`.
  - `test_workflow_templates.py` / `test_templates.py`: `__TABLE__` is `"chunks"`; the asserts that expected `vec_student03` expect `"chunks"` (table name) and `DROP TABLE IF EXISTS "chunks"`.
- [ ] **Step 2: run, confirm red.**
- [ ] **Step 3: implement.** `provision.py`: add `_ensure_vector_account(acc)` (generate `acc.pg_password = secrets.token_hex(16)` if missing, call `self.vectordb.ensure_account(acc.schema, acc.pg_role, acc.pg_password)`, `store.save()`); `setup()` calls `vectordb.ensure_database()` and `ensure_extension()` once before the account loop and `_ensure_vector_account(acc)` per account before `_ensure_content`; `reset()` does the same before re-provisioning; remove the `ensure_extension()` line from `_ensure_content`. Credential `user=acc.pg_role`, `password=acc.pg_password`, `database=self.settings.vector_database`; `__TABLE__` is `acc.table`; `_wipe` calls `self.vectordb.delete_collection(acc.schema)`. Stale-credential warning in `_ensure_content` when the existing credential type is not `postgres`. `checks.py`: `vectordb.sources(acc.schema)`. `__main__.py`: `VectorDB(settings.vector_dsn, settings.admin_dsn, database=settings.vector_database, protect=(settings.pg_database, "litellm", "postgres"))`.
- [ ] **Step 4: full suites green:** `pt` and `jt`. **Step 5: commit** `feat(provisioner): per-account vector roles, stale-credential warning`.

### Task 8c: Docs and README

**Files:** `README.md` (and `.env.example` if a `LAB_VECTOR_DB` comment fits there).

- [ ] Replace the "Shared Postgres credential" bullet with: each account has its own database role (`vec_<account>`) and schema in a separate `vectors` database; a student can edit the SQL in the Postgres nodes but can only reach their own schema, not n8n's or LiteLLM's databases and other accounts' tables; `./reset.sh <account>` recreates it. Line 35 "02 needs the collection 01 builds" → "table". The Adminer row: log in as `lab` to database `vectors` to see all schemas (`<account>.chunks`); the old `vec_<account>` table naming in the README becomes `<account>.chunks`. State in the README that after upgrading an existing lab, `./reset.sh --all` is required (Qdrant-era workflows are not migrated by `./setup.sh`).
- [ ] `grep -n "vec_<account>\|vec_…" README.md` shows only the role name where intended. **Commit** `docs: per-account vector roles, upgrade note`.
