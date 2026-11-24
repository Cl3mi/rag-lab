"""Checks run from inside the Docker network: services, models, every account, load."""
import base64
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
        results.append(_check(f"embedding {model} (base64, as n8n requests it)",
                              lambda m=model: _embedding_base64(litellm, master, m)))
    results.extend(_chat_results(settings, litellm, master))
    for acc in store.accounts():
        results.append(_check(f"account {acc.name}", lambda a=acc: _account(settings, n8n_factory, litellm, a)))
    return results


def _ollama_models(settings: Settings, http_get) -> str:
    status, body = http_get(f"{settings.ollama_url}/api/tags")
    _expect(status == 200, f"HTTP {status}")
    present = {model["name"].removesuffix(":latest") for model in json.loads(body)["models"]}
    missing = [m for m in settings.ollama_models if m.removesuffix(":latest") not in present]
    _expect(not missing, f"missing: {', '.join(missing)} (run setup.sh again)")
    return ", ".join(sorted(present))


def _embedding_base64(litellm, api_key: str, model: str) -> str:
    dim = len(litellm.embed(api_key, model, CHECK_TEXT))
    raw = litellm.embed_base64(api_key, model, CHECK_TEXT)
    _expect(isinstance(raw, str),
            "gateway ignores encoding_format - n8n would store garbage vectors")
    size = len(base64.b64decode(raw))
    _expect(size == 4 * dim, f"base64 decodes to {size} bytes, expected {4 * dim} (4 x {dim})")
    return f"{size} bytes"


def _chat_results(settings: Settings, litellm, api_key: str) -> list[Result]:
    try:
        models = litellm.chat_models(settings.embed_models)
    except Exception as exc:
        return [Result("chat via uni API", False, str(exc))]
    if not models:
        return [Result("chat via uni API", False, "no chat model configured in litellm/config.yaml")]
    return [_check(f"chat {model} via uni API", lambda m=model: _chat(litellm, api_key, m)) for model in models]


def _chat(litellm, api_key: str, model: str) -> str:
    answer = litellm.chat(api_key, model, "Antworte nur mit: ok")
    return f"answered {answer[:30]!r}"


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
    try:
        models = litellm.chat_models(settings.embed_models)
    except Exception as exc:
        return [Result("load", False, f"could not list chat models: {exc}")]
    if not models:
        return [Result("load", False, "no chat model configured in litellm/config.yaml")]
    model = models[0]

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
