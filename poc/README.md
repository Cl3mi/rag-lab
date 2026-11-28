# Offline proof-of-concept (`LAB_MODE=poc`)

Proves the university-API **proxy** (`litellm/uni_llm.py`) and the **RAG pipeline through it** work,
*without touching the real MCI AI API*. Use it when the real API is unavailable (no credentials yet,
IP blocked, off campus).

## What it does and does not prove

- **Proves:** the custom LiteLLM provider `uni/` translates OpenAI ⇄ the uni contract
  (`POST /api/v1/llm/chat`, `X-Client-ID` / `X-Client-Secret`, `data.content` / `usage`), and that
  indexing, retrieval, chat with sources and the 04-evaluate judge all run through that proxy.
- **Does not prove:** the real credentials, or the answer quality of the real uni model. A small
  local model (`qwen2.5:1.5b-instruct`) stands in, so correctness/faithfulness are weak — that is the
  model, not the pipeline. Those numbers only mean something on the tower against the real model.

## How it works

`compose.poc.yml` (layered on `compose.cpu.yml`) adds a `fake-uni` service — `poc/fake-uni/server.py`,
which speaks the exact uni contract and forwards generation to the lab's own Ollama — and repoints the
litellm container's `UNI_API_BASE` at it. The real `litellm/config.yaml` and `uni_llm.py` are used
unchanged, so every line of the adapter is exercised. The real `UNI_*` values in `.env` are ignored
in this mode and never contacted.

## Run

```bash
docker exec rag-lab-ollama-1 ollama pull qwen2.5:1.5b-instruct   # once (~1 GB)
# set LAB_MODE=poc in .env (or: source scripts/lib.sh && set_env_value LAB_MODE poc)
./setup.sh
./check.sh --rag
```

Open n8n at the lab address, log in as any account, and use **02 Chat** / the pages as a student would.

## Back to normal

Set `LAB_MODE` back (`dev` for the mock stack, `gpu` on the tower), then `./setup.sh`. The `fake-uni`
container is only created in `poc` mode; `docker rm -f rag-lab-fake-uni-1` removes a leftover one.
