import base64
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
    litellm = Stub(is_ready=ok(), chat_models=ok(["gpt-x"]), embed=ok([0.1, 0.2]),
                    embed_base64=ok(base64.b64encode(bytes(8)).decode()), chat=ok("pong"))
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


def _base64_result(ctx, value):
    settings, store = ctx
    n8n, litellm, qdrant, http_get = good_services()
    litellm.embed_base64 = ok(value)
    results = run_checks(settings, store, n8n, litellm, qdrant, http_get)
    return next(r for r in results if r.name == "embedding embed-a (base64, as n8n requests it)")


def test_base64_embedding_check_passes_with_correct_length(ctx):
    assert _base64_result(ctx, base64.b64encode(bytes(8)).decode()).ok


def test_base64_embedding_check_fails_when_gateway_returns_floats(ctx):
    result = _base64_result(ctx, [0.1, 0.2])
    assert not result.ok and "ignores encoding_format" in result.detail


def test_base64_embedding_check_fails_on_wrong_length(ctx):
    result = _base64_result(ctx, base64.b64encode(bytes(5)).decode())
    assert not result.ok and "8" in result.detail


def test_no_chat_model_configured_fails(ctx):
    settings, store = ctx
    n8n, litellm, qdrant, http_get = good_services()
    litellm.chat_models = ok([])
    results = run_checks(settings, store, n8n, litellm, qdrant, http_get)
    assert not next(r for r in results if r.name.startswith("chat ")).ok


def test_every_chat_model_gets_its_own_result(ctx):
    settings, store = ctx
    n8n, litellm, qdrant, http_get = good_services()
    litellm.chat_models = ok(["gpt-x", "gpt-y"])
    answered = []
    litellm.chat = lambda key, model, prompt: answered.append(model) or "ok"
    results = run_checks(settings, store, n8n, litellm, qdrant, http_get)
    names = [r.name for r in results]
    assert "chat gpt-x via uni API" in names and "chat gpt-y via uni API" in names
    assert answered[:2] == ["gpt-x", "gpt-y"]


def test_one_failing_chat_model_does_not_hide_the_others(ctx):
    settings, store = ctx
    n8n, litellm, qdrant, http_get = good_services()
    litellm.chat_models = ok(["gpt-x", "gpt-y"])
    def chat(key, model, prompt):
        if model == "gpt-x":
            raise RuntimeError("down")
        return "ok"
    litellm.chat = chat
    by_name = {r.name: r for r in run_checks(settings, store, n8n, litellm, qdrant, http_get)}
    assert not by_name["chat gpt-x via uni API"].ok and by_name["chat gpt-y via uni API"].ok


def test_run_load_reports_each_account_and_summary(ctx):
    settings, store = ctx
    _, litellm, _, _ = good_services()
    results = run_load(settings, store, litellm)
    assert len(results) == 11
    assert results[-1].name == "load summary" and results[-1].ok


def test_format_results_marks_pass_and_fail():
    text = format_results([Result("a", True, "fine"), Result("b", False, "bad")])
    assert "PASS  a" in text and "FAIL  b" in text and "1 of 2 checks failed" in text


def test_run_load_without_chat_model_returns_failed_result(ctx):
    settings, store = ctx
    _, litellm, _, _ = good_services()
    litellm.chat_models = ok([])
    (result,) = run_load(settings, store, litellm)
    assert result.name == "load" and not result.ok


def test_run_load_when_model_lookup_raises_returns_failed_result(ctx):
    settings, store = ctx
    _, litellm, _, _ = good_services()
    litellm.chat_models = boom
    (result,) = run_load(settings, store, litellm)
    assert not result.ok and "down" in result.detail


def test_run_load_reports_one_failed_embed(ctx):
    settings, store = ctx
    _, litellm, _, _ = good_services()

    def embed(key, model, text):
        if key == "sk-student01":
            raise RuntimeError("embed broke")
        return [0.1]

    litellm.embed = embed
    results = run_load(settings, store, litellm)
    assert "1 failed" in results[-1].detail and not results[-1].ok


def test_ollama_models_match_tags(ctx):
    settings, store = ctx
    n8n, litellm, qdrant, _ = good_services()
    http_get = lambda url: (200, '{"models":[{"name":"bge-m3:567m"},{"name":"nomic-embed-text:latest"}]}')
    results = run_checks(settings, store, n8n, litellm, qdrant, http_get)
    # "bge-m3" is installed only as bge-m3:567m, which is not the default tag, so it counts as missing
    failed = {r.name: r.detail for r in results if not r.ok}
    assert "bge-m3" in failed["ollama models"] and "nomic" not in failed["ollama models"]
