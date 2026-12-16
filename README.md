# RAG Lab

[![CI](https://github.com/Cl3mi/rag-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/Cl3mi/rag-lab/actions/workflows/ci.yml)

Pre-configured n8n RAG lab for a Business Informatics master course: one tower PC serves
10 isolated n8n accounts (`student01`-`student08`, `tutor01`-`tutor02`) with ready-made access to the university LLMs,
local embedding models (GPU), a vector database and a document parser. Students only need a browser.

Design: `docs/superpowers/specs/2026-11-24-n8n-rag-lab-design.md`

## Requirements (tower)

Ubuntu LTS, NVIDIA driver + NVIDIA Container Toolkit, internet access, and:

- Docker from Docker's apt repository, **not snap** (snap Docker does not work with the NVIDIA Container Toolkit),
  with Compose >= 2.24.
- Your user must be in the `docker` group. Never run the scripts with `sudo` (they ask for it themselves where needed).
- `curl` installed.

## First-time setup

```bash
git clone <repo> rag-lab && cd rag-lab
./setup.sh                    # 1st run: creates .env with generated secrets, then stops and asks for the UNI_* values
nano .env                     # fill in UNI_API_BASE, UNI_API_KEY, UNI_CLIENT_ID (nothing else)
nano litellm/config.yaml      # see "Uni API setup"
./setup.sh                    # 2nd run: takes a while (images + models)
./check.sh                    # must end with "0 failed"
```

- Access cards to print: `state/handouts.html`.
- **Instructor login:** printed at the end of `setup.sh` and stored in `.env` (`LAB_OWNER_EMAIL` / `LAB_OWNER_PASSWORD`).
  This is n8n's **admin** account — it sees every account's workflows but not their credentials, so running a student's
  workflow here fails at the first credential node and n8n redacts the output ("credential you don't have access to").
  **To demo or test the lab, log in with a student or tutor account** (e.g. `tutor01`), where everything is visible.
- **Students** log in at the tower address with the **email** on their card (`studentXX@lab.local`), not a username.
  First step on any account: run **01 Index** once, then open **02 Chat** (02 needs the table 01 builds).

In `gpu` mode the first `./setup.sh` creates `.env`, fills in all secrets and `LAB_HOST`, and then stops with an error
because `UNI_API_BASE` / `UNI_API_KEY` / `UNI_CLIENT_ID` are empty (starts nothing). That is expected:
fill them in and run `./setup.sh` again.

### Uni API setup

The MCI AI API is not OpenAI-compatible (`POST /api/v1/llm/chat`, headers `X-Client-ID` / `X-Client-Secret`).
LiteLLM translates through the custom provider `uni/` in `litellm/uni_llm.py`, so n8n still talks plain OpenAI.
In `.env`: `UNI_API_BASE` is the bare host (no path), `UNI_CLIENT_ID` goes into `X-Client-ID`, `UNI_API_KEY` into
`X-Client-Secret`.

`litellm/config.yaml` maps `uni-gpt` → `gpt-4o` and `uni-mistral` → `Mistral-Large-3`. Each `model_name` is the name
students see in n8n; to use another uni model (`gpt-5.2`, `gpt-5-nano`, `o3`), change `model: uni/<id>`.
`uni-gpt` is also the model of 02 Chat and the judge in 04 Evaluate. Embeddings stay on the tower (Ollama).

### `.env` rules

- **Never put placeholder values into `.env`.** `setup.sh` only fills *empty* values (secrets, passwords, `LAB_HOST`).
- If `.env` is lost while the Docker volumes still exist, `setup.sh` refuses to continue (the old secrets are needed to
  read the data). Restore the old `.env`, or wipe everything with `docker compose down -v`.

### Public access (optional)

By default students reach the lab on the LAN (`http://LAB_HOST`). To instead make a **public subdomain the single
entry point** in class — useful when students are not on the tower's network — set `PUBLIC_HOST` in `.env`. That
turns on an opt-in overlay (`compose.tunnel.yml`): a `cloudflared` container serves `https://<PUBLIC_HOST>` through
a Cloudflare tunnel, and Caddy puts one shared **basic-auth** credential in front. Full functionality (editor login,
workflow edits, re-index/evaluate, the chunk-inspector and results pages) works through the domain.

One-time setup:

1. In **Cloudflare Zero Trust → Networks → Tunnels**: create a tunnel, add a **public hostname** for your
   subdomain pointing at **`http://caddy:80`**, and copy the tunnel **token**. (You can create this from any
   machine; the token is not machine-bound. Run the `cloudflared` connector on only one machine at a time.)
2. Hash the class password: `docker run --rm caddy:2.11.9-alpine caddy hash-password --plaintext 'YOUR-PASSWORD'`.
3. In `.env` set `PUBLIC_HOST=n8n.clxmi.com`, `TUNNEL_TOKEN=…`, `BASIC_AUTH_USER=class`, `BASIC_AUTH_HASH='…'`.
4. `./setup.sh` then `./check.sh`. `./show-access.sh` now prints the public URL + the basic-auth hint.

While this is on, the public domain is **the** way in; the raw LAN-IP editor/webhook links are no longer canonical.
Cleanup afterwards: blank those four `.env` lines and run `./setup.sh` (overlay off, back to LAN), then delete the
tunnel in the Cloudflare dashboard. `TUNNEL_TOKEN` and `BASIC_AUTH_HASH` live only in `.env` (gitignored).

### Re-running `setup.sh`

Always safe (unless `state/accounts.json` was lost: then the accounts are recreated empty). It never deletes student work; keys and credentials are repaired in place.
If a student changed their n8n password, setup skips that account and says so. `./reset.sh studentXX` restores the
printed password (and deletes that student's work).

### n8n rate limits

| Limit | What you notice |
|---|---|
| 5 logins per minute per email | Several quick logins as the same account give "too many requests". Wait a minute. |
| 10 invitations per 5 minutes | After a lost state file, `setup.sh` may pause up to about 5 minutes. It prints the wait. |

## Installing on the tower and the hardware test

**Easy way (recommended):** clone, plug in the USB stick with the `.env`, run one command.

```bash
git clone git@github.com:Cl3mi/rag-lab.git rag-lab && cd rag-lab     # or: git pull
./install-tower.sh --stress          # finds .env (here or on the stick), checks the machine, installs, tests
```

The tower has **one GPU**: `setup.sh` puts ollama and docling both on GPU 0 (`OLLAMA_GPU`/`DOCLING_GPU` in `.env`;
two GPUs split them automatically). The local model (workflow 06) is optional there: a failure shows as WARN, and the lab's
chat runs on the remote uni API.

`./install-tower.sh` can be run again at any time. It (1) checks the machine: docker, the GPU (one is enough), containers can use the
GPU, free ports 80/443, disk space, registry reachable; (2) finds the `.env` (in the repo, on a mounted USB stick, or
`./install-tower.sh /path/to/.env`), fixes Windows line endings, checks `LAB_MODE=gpu` and `UNI_*` (plus the tunnel
values when `PUBLIC_HOST` is set) and refuses to swap in a `.env` with a different encryption key over existing data;
(3) runs `./setup.sh`, retried up to 3 times (image pulls fail now and then); (4) resets the accounts once if an old
Qdrant install is found; (5) runs `./tower-test.sh`. It stops at the first problem with the fix next to it.
`--check-only` does only steps 1-2 (do this first, before the lecture room), `--no-test` skips the test.
The `.env` can be copied in before or after the clone: put it in the repo directory, or leave it on the stick.
Log: `state/install-<time>.log`.

By hand (what the script does):

```bash
git pull                      # master
docker compose down           # only when an older version is running (frees the old Qdrant containers)
./setup.sh                    # builds the pgvector image, pulls qwen2.5:3b, adds it to an old .env, creates workflow 06
./reset.sh --all              # once, when upgrading: the old workflows are Qdrant-era (setup prints !! lines)
./tower-test.sh --stress      # the whole hardware test, about 15-25 minutes
```

`./tower-test.sh` checks, in order: preflight (`LAB_MODE=gpu`, GPUs, the three Ollama models), `./check.sh`
(services, GPUs, embeddings, every account), `--share` (workflow 06 end to end with the real local model),
`--load` (10 parallel embed + chat requests), `--rag` (retrieval regression: naive 2/8 → fixed 8/8) and, with
`--stress`, **8 students at once**: all index the documents (Docling + embeddings + pgvector), all run 04 Evaluate
(9 questions each through 02 and the LLM), all ask 06 three times. It reports median/max time per phase, the GPU
memory and utilisation peaks, and whether all three Ollama models stayed resident. The stress test resets
`student01-08` when it is done. Everything is logged to `state/tower-test-<time>.log`; exit code 0 = ready.
With the real uni model the WARN lines of `--rag` (correctness, q09) should disappear. Run it **in `gpu` mode** on the
tower (`./setup.sh` without `--dev`/`--cpu`); dev mode mocks the models and proves nothing about the hardware.

## Test day (days before the lecture, in the lecture room)

1. Connect the tower to the student LAN. Pick the address on the student LAN: `./show-access.sh --ip <address> --apply`.
2. `./diagnose-network.sh`. Fix every FAIL (the hints say how).
3. On 2-3 room PCs and one phone: open `http://<tower-ip>/lab-check`. Every row must be green.
   - If **WebSocket** is red but **Server-sent events** is green: set `N8N_PUSH_BACKEND=sse` in `.env`,
     run `./setup.sh`, then test again.
4. Log in on a room PC as `tutor01@lab.local`, open **00 Connection test**, click **Execute workflow**. All nodes must turn green.
5. `./check.sh --load`. Note the load summary time.
   Then `./check.sh --rag` (RAG regression on the hidden `ragcheck` account, a few minutes). It must end without
   FAIL; note the metrics table. With the real uni model the WARN lines (correctness, q09) should disappear.
6. Repeat 1-4 with **our own WiFi router** (fallback), see below. `/lab-check` must also be green on one personal
   laptop/phone connected to the fallback WiFi (the same WebSocket/SSE hint applies).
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
| Do the RAG workflows still work end to end? | `./check.sh --rag` |
| Is everything OK? | `./check.sh` |
| Rebuild the document corpus (only after changing `corpus/`) | `./corpus/build.sh` (needs the running stack) |
| Look at the vector database | Adminer at `http://localhost:8081` on the tower: system *PostgreSQL*, server `postgres`, user `lab`, password `POSTGRES_PASSWORD` from `.env`, database `vectors`, one schema per account (`<account>.chunks`) |

`show-access.sh` options:

| Option | Effect |
|---|---|
| `--ip <address>` | Use this interface address (required when the tower has several). |
| `--apply` | Also write it to `LAB_HOST`, restart n8n and regenerate the cards. Without it, only a warning. |
| `--force` | Allow `--apply` with an address that is not on this machine. |
| `--mdns` | Also announce `http://rag-lab.local` (needs `avahi-utils`, uses sudo). |

`./handouts.sh` regenerates the access cards alone.

## Document corpus

`lab/docs/` holds the five files of the fictional MCIT Consulting GmbH (built from `corpus/`, committed, so the
tower needs no build). Each carries one real-world RAG problem; `corpus/golden-set.yaml` has the evaluation
questions with instructor notes. Details: `docs/superpowers/specs/2026-11-24-document-corpus-design.md`.

## RAG workflows

Every account gets seven workflows (details: `docs/superpowers/specs/2026-11-24-rag-workflows-design.md`):

| Workflow | What it is |
|---|---|
| 00 Connection test | Checks the account's credentials |
| 01 Index documents | Reads `/lab/docs`, extracts, chunks, embeds into the account's vector table (`<account>.chunks`, dropped on every run) |
| 02 Chat | Chat with the documents; the answer lists its sources ("📎 Quellen") |
| 03 Chunk inspector | Page `http://<tower>/webhook/<account>/chunks`: what is stored, boilerplate in red |
| 04 Evaluate | Runs the 9 golden questions through 02 Chat and saves a labelled run |
| 05 Results | Page `http://<tower>/webhook/<account>/results`: all runs and the latest run per question |
| 06 Ask the Excel | Separate from the RAG loop: an agent answers questions about one shared Excel file with a local model (see below) |

The workflows start **naive**. Fixes are deactivated nodes; students select one and press `D`, then re-index (01) and
re-evaluate (04, after changing the run label). 01: *Remove boilerplate*, *Format fix*, *Rows as records*, *Use Docling*.
02: *Score threshold* (0.55), *Strict prompt*. The page URLs are also on the handout cards. The hidden account
`ragcheck` is used only by `./check.sh --rag` and `--share` and never appears on the cards.

### Shared file and local model (workflow 06)

`lab/share/Mitarbeiter-Fakten.xlsx` (five facts about the company, one per row, columns `Thema` and `Fakt`) is mounted
read-only into n8n at `/lab/share`, so every student reads **the same file**: edit it once on the tower and the next
question of every student already sees the change. It is separate from `lab/docs`, so 01 never indexes it and the RAG
numbers stay the same. `corpus/build.sh` regenerates it (`corpus/src/06-mitarbeiter-fakten.yaml`); one fact, the
mascot, is invented so a correct answer proves the sheet was read.

06 reads the sheet, turns the rows into plain text and hands them to an n8n **AI Agent** together with the question; no
chunking, no embeddings. The agent's model is `local-chat` (`qwen2.5:3b` on the tower GPU through LiteLLM and Ollama,
mocked in dev mode), which keeps working without the university API. `./setup.sh` pulls and warms the model; Ollama
keeps all three models resident (`OLLAMA_MAX_LOADED_MODELS=4`, 4k context, 10 parallel requests).
`./check.sh --share` runs 06 as `ragcheck` and asks `local-chat` eight questions at once. An existing lab only needs
`docker compose up -d` (for the new mount) and `./setup.sh` (adds 06, no reset). Changing the file's columns breaks 06
on purpose with an error naming the file; Nextcloud or Google Drive are not part of the lab.

## Running the lecture

1. Everyone runs **01 Index documents** unchanged, chats a little in **02 Chat** (button *Open chat*), then opens the
   chunk inspector: headers/footers in red, words split at line ends (`Pass-` / `wörter`), the Excel sheet as one CSV blob.
2. **04 Evaluate** with label `naive`, then open the results page.
3. One fix at a time, on the simple parser: Remove boilerplate → Format fix → Rows as records → Score threshold +
   Strict prompt. Each time: save, re-run 01 (for 01 fixes), change the label in 04's *Run label*, run 04.
   *Save 02 Chat before running 04* — Evaluate uses the saved version of Chat.
4. Reveal: **three** documents are outdated duplicates — `Reisekosten-Richtlinie_2023.pdf`, `Mitarbeiterhandbuch_2022.pdf`
   and `IT-Leitfaden_2021.pdf`. Each stale twin is cleaner and more question-like than its current counterpart (the 2021
   IT guide is intact where the current one is split across line ends), so on naive it out-ranks the right document. The
   2022 handbook even invents a Weiterbildungsbudget that the current policy does not contain, so naive answers q09 with a
   made-up figure. Students exclude all three in 01's *Read files* with `/lab/docs/{Projekt-*,*_2025*}` — keep the Excel
   plus everything from 2025 (n8n's file selector does not support `!(…)`).
5. Enable **Use Docling**: a better parser fixes several problems at once (also headers/footers). Discuss what is still
   imperfect in the inspector (`&amp;`, ` · · ·` in table cells).

Measured on the PoC stack (`LAB_MODE=poc`, chat generated via a small local Ollama model; simple fixes = Remove
boilerplate, Format fix, Rows as records; fixed states also exclude **all three** stale files). Correctness and
faithfulness depend on the chat model — confirm them on the tower against the real model with `./check.sh --rag`:

| State | Top-1 hit rate | Context noise |
|---|---|---|
| naive | 2/8 | 8 % |
| simple + fixes | 8/8 | 0 % |
| Docling + Rows as records | 8/8 | 0 % |

Naive loses the top chunk wherever a stale twin out-ranks the current document — q01 (2022 handbook echo), q03/q04/q05
(2023 travel echoes) and q06/q07 (2021 IT guide, clean vs the `~`-split current one): six of the eight answerable
questions. Only q02 (the 2022 handbook's Krankmeldung echo loses the tie to the current doc) and q08 (the Excel, which
has no stale twin) survive, so naive top-1 lands at **2/8**. Excluding all three stale files brings every answer chunk to
rank 1 (**8/8**), and removing boilerplate drives context noise to 0.

These two metrics are deterministic. **Correctness and faithfulness are model-dependent** and were measured here only
with the small PoC stand-in model — it invents numbers and does not gain from cleaner context, so the correctness gap
does not appear offline (naive and fixed both sit around 5–6/9). Measure them on the tower with the real model: naive
should answer q01/q02/q05/q06/q07 from the stale duplicates (e.g. 35 € instead of 40 €, 2 instead of 3 Home-Office days,
8 instead of 14 password characters) and quote a made-up Weiterbildungsbudget for q09, while the fixed states answer from
the current documents and q09 abstains.

With three stale duplicates poisoning most of the nine questions, naive gets many answers wrong or outdated and the
dedup fix recovers them; Format fix and Rows as records mostly affect the chunk inspector and answer text rather than the
top-1 metric.

## After the lecture

`./revoke-keys.sh` (students lose model access). Before the next course run: `./setup.sh` (new keys) and `./reset.sh --all`.

## Laptop fallback / development

`./setup.sh --cpu` (no GPUs, real uni API) or `./setup.sh --dev` (no GPUs, mock chat model, no uni key needed).

## Known limitations

- **Vector database access.** Each account has its own database role (`vec_<account>`) and schema in a separate
  `vectors` database. A student can edit the SQL in the Postgres nodes, but only reaches their own schema: not n8n's or
  LiteLLM's databases, not other accounts' tables, and no shell access via `COPY … PROGRAM`. `./reset.sh <account>`
  recreates the role, schema and credential.
- **Upgrading an existing lab.** Workflows created before the Qdrant → pgvector change are not migrated by `./setup.sh`
  (it only warns with a `!!` line). Run `./reset.sh --all` once; this wipes all accounts' workflows and data.
- **Ollama has no authentication.** A student could delete a model through an HTTP Request node.
  `./check.sh` shows it (missing model) and `./setup.sh` restores it.
- **Docling without CUDA.** On the tower, `./check.sh` warns if Docling cannot use CUDA. It then runs on the CPU,
  which is slower; alternatively switch `DOCLING_IMAGE` in `.env`.

## Troubleshooting

- **Results did not change after a fix:** 01 not re-run after an index fix, or 02 Chat not saved before running 04.
- **Chat finds nothing / wrong chunks:** the embedding model in 01 (*Embeddings*) and 02 (*Embed question*) must be the
  same. A file pattern that matches nothing in *Read files* also leaves an empty index (01 still succeeds).
- **A page returns 404:** `./setup.sh` publishes the pages again (it never overwrites student work).
- **n8n sees no files in `/lab/docs`** (01 fails at *Read files*: "No file(s) found") after `lab/` was deleted and
  re-created on the host (e.g. by a git operation): the container still holds the old directory.
  `docker compose ... restart n8n` (no `down`) re-attaches it.

- `/lab-check` does not load from room PCs, but works on the tower: if the campus network uses 172.17-172.31.x.x,
  Docker's bridge networks can collide with it. Fix: set `default-address-pools` in `/etc/docker/daemon.json`
  (for example base `10.200.0.0/16`, size 24), restart Docker, then `./setup.sh`.

## Tests

```bash
./run-tests.sh      # all suites; needs no .env
```
