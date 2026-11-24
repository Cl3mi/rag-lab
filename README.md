# RAG Lab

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
./setup.sh                    # 1st run: creates .env with generated secrets, then stops and asks for UNI_API_BASE / UNI_API_KEY
nano .env                     # fill in UNI_API_BASE and UNI_API_KEY (nothing else)
nano litellm/config.yaml      # see "Uni API setup"
./setup.sh                    # 2nd run: takes a while (images + models)
./check.sh                    # must end with "0 failed"
```

- Access cards to print: `state/handouts.html`.
- **Instructor login:** printed at the end of `setup.sh` and stored in `.env` (`LAB_OWNER_EMAIL` / `LAB_OWNER_PASSWORD`).
- **Students** log in at the tower address with the **email** on their card (`studentXX@lab.local`), not a username.

In `gpu` mode the first `./setup.sh` creates `.env`, fills in all secrets and `LAB_HOST`, and then stops with an error
because `UNI_API_BASE` / `UNI_API_KEY` are empty (starts nothing). It stops the same way while
`litellm/config.yaml` still contains `REPLACE-WITH-UNI-MODEL-ID`. That is expected: fix it and run `./setup.sh` again.

### Uni API setup

In `litellm/config.yaml`, replace **both** `REPLACE-WITH-UNI-MODEL-ID` entries with real uni model IDs.
Each `model_name` (`uni-gpt`, `uni-claude`) is the name students see in n8n; rename it if you like.
Embeddings stay on the tower (Ollama) and need no change.

### `.env` rules

- **Never put placeholder values into `.env`.** `setup.sh` only fills *empty* values (secrets, passwords, `LAB_HOST`).
- If `.env` is lost while the Docker volumes still exist, `setup.sh` refuses to continue (the old secrets are needed to
  read the data). Restore the old `.env`, or wipe everything with `docker compose down -v`.

### Re-running `setup.sh`

Always safe (unless `state/accounts.json` was lost: then the accounts are recreated empty). It never deletes student work; keys and credentials are repaired in place.
If a student changed their n8n password, setup skips that account and says so. `./reset.sh studentXX` restores the
printed password (and deletes that student's work).

### n8n rate limits

| Limit | What you notice |
|---|---|
| 5 logins per minute per email | Several quick logins as the same account give "too many requests". Wait a minute. |
| 10 invitations per 5 minutes | After a lost state file, `setup.sh` may pause up to about 5 minutes. It prints the wait. |

## Test day (days before the lecture, in the lecture room)

1. Connect the tower to the student LAN. Pick the address on the student LAN: `./show-access.sh --ip <address> --apply`.
2. `./diagnose-network.sh`. Fix every FAIL (the hints say how).
3. On 2-3 room PCs and one phone: open `http://<tower-ip>/lab-check`. Every row must be green.
   - If **WebSocket** is red but **Server-sent events** is green: set `N8N_PUSH_BACKEND=sse` in `.env`,
     run `./setup.sh`, then test again.
4. Log in on a room PC as `tutor01@lab.local`, open **00 Connection test**, click **Execute workflow**. All nodes must turn green.
5. `./check.sh --load`. Note the load summary time.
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
| Is everything OK? | `./check.sh` |
| Rebuild the document corpus (only after changing `corpus/`) | `./corpus/build.sh` (needs the running stack) |
| Look at the vector database | `http://<tower>:6333/dashboard` (API key: `QDRANT_API_KEY` in `.env`) |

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

## After the lecture

`./revoke-keys.sh` (students lose model access). Before the next course run: `./setup.sh` (new keys) and `./reset.sh --all`.

## Laptop fallback / development

`./setup.sh --cpu` (no GPUs, real uni API) or `./setup.sh --dev` (no GPUs, mock chat model, no uni key needed).

## Known limitations

- **Shared Qdrant key.** All accounts use one Qdrant API key, so a technically skilled student could delete another
  student's index through an HTTP Request node. Fix: `./reset.sh <account>` for the affected account, then re-index.
- **Ollama has no authentication.** A student could delete a model through an HTTP Request node.
  `./check.sh` shows it (missing model) and `./setup.sh` restores it.
- **Docling without CUDA.** On the tower, `./check.sh` warns if Docling cannot use CUDA. It then runs on the CPU,
  which is slower; alternatively switch `DOCLING_IMAGE` in `.env`.

## Troubleshooting

- `/lab-check` does not load from room PCs, but works on the tower: if the campus network uses 172.17-172.31.x.x,
  Docker's bridge networks can collide with it. Fix: set `default-address-pools` in `/etc/docker/daemon.json`
  (for example base `10.200.0.0/16`, size 24), restart Docker, then `./setup.sh`.

## Tests

```bash
./run-tests.sh      # all suites; needs no .env
```
