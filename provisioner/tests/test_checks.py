import base64
import fnmatch
import random

import pytest

from lab.accounts import AccountStore
from lab import rag
from lab.checks import RAG_DOCS, STALE_DOCS, Result, format_results, run_checks, run_load, run_rag_check, run_share_check, run_stress_check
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
                                  "LITELLM_MASTER_KEY": "sk-m", "POSTGRES_PASSWORD": "pgpw",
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
    vectordb = Stub(is_ready=ok())
    http_get = lambda url: (200, '{"models":[{"name":"bge-m3:latest"},{"name":"nomic-embed-text:latest"},{"name":"qwen2.5:3b"}]}')
    return n8n, litellm, vectordb, http_get


def test_all_green(ctx):
    settings, store = ctx
    results = run_checks(settings, store, *good_services())
    assert all(r.ok for r in results), format_results(results)
    names = [r.name for r in results]
    assert "n8n ready" in names and "account student01" in names and "account tutor02" in names


def test_missing_ollama_model_and_failed_login_are_reported(ctx):
    settings, store = ctx
    n8n, litellm, vectordb, _ = good_services()
    http_get = lambda url: (200, '{"models":[{"name":"bge-m3:latest"}]}')
    calls = iter([Stub(is_ready=ok())] + [Stub(login=boom)] * 10)
    results = run_checks(settings, store, lambda: next(calls), litellm, vectordb, http_get)
    failed = {r.name: r.detail for r in results if not r.ok}
    assert "nomic-embed-text" in failed["ollama models"]
    assert "down" in failed["account student01"]


def _base64_result(ctx, value):
    settings, store = ctx
    n8n, litellm, vectordb, http_get = good_services()
    litellm.embed_base64 = ok(value)
    results = run_checks(settings, store, n8n, litellm, vectordb, http_get)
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
    n8n, litellm, vectordb, http_get = good_services()
    litellm.chat_models = ok([])
    results = run_checks(settings, store, n8n, litellm, vectordb, http_get)
    assert not next(r for r in results if r.name.startswith("chat ")).ok


def test_every_chat_model_gets_its_own_result(ctx):
    settings, store = ctx
    n8n, litellm, vectordb, http_get = good_services()
    litellm.chat_models = ok(["gpt-x", "gpt-y"])
    answered = []
    litellm.chat = lambda key, model, prompt: answered.append(model) or "ok"
    results = run_checks(settings, store, n8n, litellm, vectordb, http_get)
    names = [r.name for r in results]
    assert "chat gpt-x" in names and "chat gpt-y" in names
    assert answered[:2] == ["gpt-x", "gpt-y"]


def test_one_failing_chat_model_does_not_hide_the_others(ctx):
    settings, store = ctx
    n8n, litellm, vectordb, http_get = good_services()
    litellm.chat_models = ok(["gpt-x", "gpt-y"])
    def chat(key, model, prompt):
        if model == "gpt-x":
            raise RuntimeError("down")
        return "ok"
    litellm.chat = chat
    by_name = {r.name: r for r in run_checks(settings, store, n8n, litellm, vectordb, http_get)}
    assert not by_name["chat gpt-x"].ok and by_name["chat gpt-y"].ok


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
    n8n, litellm, vectordb, _ = good_services()
    http_get = lambda url: (200, '{"models":[{"name":"bge-m3:567m"},{"name":"nomic-embed-text:latest"}]}')
    results = run_checks(settings, store, n8n, litellm, vectordb, http_get)
    # "bge-m3" is installed only as bge-m3:567m, which is not the default tag, so it counts as missing
    failed = {r.name: r.detail for r in results if not r.ok}
    assert "bge-m3" in failed["ollama models"] and "nomic" not in failed["ollama models"]


def test_format_results_prints_warn_and_does_not_count_it_as_failure():
    text = format_results([Result("a", True), Result("w", True, "meh", warn=True)])
    assert "WARN  w  - meh" in text
    assert "All checks passed (1 warning)." in text


# ---- RAG regression (fake driver, canned runs per state) ----

ALL_DOCS = {"IT-Leitfaden_2025.pdf", "IT-Leitfaden_2021.pdf",
            "Mitarbeiterhandbuch_2025.pdf", "Mitarbeiterhandbuch_2022.pdf",
            "Projekt-Wissensdatenbank.xlsx",
            "Reisekosten-Richtlinie_2023.pdf", "Reisekosten-Richtlinie_2025.pdf"}


def canned_run(noise, misses=(), correct=9, faithful=9, q09_abstains=True):
    details = [{"id": f"q{i:02d}", "hit": f"q{i:02d}" not in misses} for i in range(1, 9)]
    details.append({"id": "q09", "hit": None})
    for i, d in enumerate(details):
        d["correct"] = i < correct
        d["faithful"] = i < faithful
    details[8]["correct"] = q09_abstains
    answerable = [d for d in details if d["hit"] is not None]
    return {"context_noise": noise, "hit_rate": sum(d["hit"] for d in answerable) / 8,
            "correctness": sum(d["correct"] for d in details) / 9,
            "faithfulness": sum(d["faithful"] for d in details) / 9, "details": details}


def good_runs():
    # naive misses mirror the measured PoC behaviour: the three stale twins poison q01 (handbook),
    # q03/q04/q05 (travel) and q06/q07 (IT); q02 and q08 survive. 2/8 top-1, q05 missing, q09 not abstaining.
    return {"naive": canned_run(0.09, misses=("q01", "q03", "q04", "q05", "q06", "q07"),
                                correct=3, faithful=2, q09_abstains=False),
            "simple+fixes": canned_run(0.0),
            "docling": canned_run(0.02)}


class FakeDriver:
    def __init__(self, runs, fail_state=None):
        self.runs, self.fail_state = runs, fail_state
        self.state = None
        self.calls = []

    def configure(self, session, name, enable=(), disable=(), parameters=None):
        self.calls.append(("configure", name, tuple(enable), parameters))

    def set_run_label(self, session, label):
        self.state = label

    def run(self, session, name, trigger="Start"):
        self.calls.append(("run", name))
        if self.state == self.fail_state:
            raise RuntimeError(f"{name} error: boom")
        return "E1"

    def latest_run(self, session):
        return self.runs[self.state]


def rag_check(ctx, runs=None, fail_state=None, pages=None):
    settings, store = ctx
    events = []
    driver = FakeDriver(runs or good_runs(), fail_state)
    provisioner = Stub(reset=lambda names: events.append(("reset", tuple(names))))
    n8n = lambda: Stub(login=lambda email, password: events.append(("login", email)))
    def sources(schema):
        events.append(("sources", schema))
        return ALL_DOCS if driver.state == "naive" else ALL_DOCS - STALE_DOCS
    vectordb = Stub(sources=sources)
    pages = pages or {"/webhook/ragcheck/chunks": (200, "<h1>Chunk inspector</h1>"),
                      "/webhook/ragcheck/results": (200, "<h1>Evaluation results</h1>")}
    http_get = lambda url: pages[url.removeprefix(settings.n8n_url)]
    results, summary = run_rag_check(settings, store, n8n, provisioner, vectordb, http_get, driver=driver)
    return results, summary, events, driver


def test_rag_check_all_pass_with_good_runs(ctx):
    results, summary, events, driver = rag_check(ctx)
    assert all(r.ok and not r.warn for r in results), format_results(results)
    names = [r.name for r in results]
    assert "rag naive: q05 top-1 miss (2023 file wins)" in names
    assert "rag docling: context noise < 1/2 naive" in names
    assert "rag page chunks" in names and "rag page results" in names
    assert "naive" in summary and "docling" in summary and "q05" in summary
    index_config = next(c for c in driver.calls if c[0] == "configure" and c[1] == "01 Index documents"
                        and c[2] == ("Use Docling", "Rows as records"))
    assert index_config[3] == {"Read files": {"fileSelector": rag.DOCS_WITHOUT_STALE}}


def test_rag_check_resets_first_and_last(ctx):
    _, _, events, _ = rag_check(ctx)
    assert events[0] == ("reset", ("ragcheck",)) and events[-1] == ("reset", ("ragcheck",))
    assert ("login", "ragcheck@lab.local") in events
    assert ("sources", "ragcheck") in events  # queried by schema, not by table


def test_rag_check_fails_when_q05_hits_naive(ctx):
    runs = good_runs()
    runs["naive"] = canned_run(0.09, correct=4, faithful=4, q09_abstains=False)
    results, *_ = rag_check(ctx, runs)
    failed = {r.name: r.detail for r in results if not r.ok}
    assert "rag naive: q05 top-1 miss (2023 file wins)" in failed
    assert "rag simple+fixes: top-1 hit rate >= 7/8 and > naive" in failed  # 8/8 is not > 8/8


def test_rag_check_fails_when_naive_hit_rate_too_high(ctx):
    runs = good_runs()
    runs["naive"] = canned_run(0.09, misses=("q05",), correct=2, faithful=2, q09_abstains=False)  # 7/8
    results, *_ = rag_check(ctx, runs)
    failed = {r.name: r.detail for r in results if not r.ok}
    assert "rag naive: top-1 hit rate <= 3/8" in failed


def test_rag_check_low_correctness_is_a_warning_not_a_failure(ctx):
    runs = good_runs()
    runs["simple+fixes"] = canned_run(0.0, correct=5)  # + q09 abstains = 6/9
    results, *_ = rag_check(ctx, runs)
    warned = {r.name: r.detail for r in results if r.warn}
    assert all(r.ok for r in results), format_results(results)
    assert "6/9" in warned["rag simple+fixes: correctness >= 7/9"]
    assert "All checks passed (1 warning)." in format_results(results)


def test_rag_check_failed_state_is_reported_and_next_state_still_runs(ctx):
    results, _, events, driver = rag_check(ctx, fail_state="simple+fixes")
    failed = {r.name: r.detail for r in results if not r.ok}
    assert "boom" in failed["rag simple+fixes: index + evaluate"]
    assert "rag docling: index + evaluate" not in failed
    assert events.count(("reset", ("ragcheck",))) == 4  # one per state + final


@pytest.mark.parametrize("stale_left,remaining", [
    ("Reisekosten-Richtlinie_2023.pdf", ALL_DOCS),
    ("Mitarbeiterhandbuch_2022.pdf", ALL_DOCS - {"Reisekosten-Richtlinie_2023.pdf"}),
    ("IT-Leitfaden_2021.pdf", ALL_DOCS - {"Reisekosten-Richtlinie_2023.pdf", "Mitarbeiterhandbuch_2022.pdf"}),
])
def test_rag_check_fails_when_a_stale_file_is_still_indexed(ctx, stale_left, remaining):
    settings, store = ctx
    driver = FakeDriver(good_runs())
    provisioner = Stub(reset=lambda names: None)
    n8n = lambda: Stub(login=ok(None))
    http_get = lambda url: (200, "Chunk inspector Evaluation results")
    results, _ = run_rag_check(settings, store, n8n, provisioner, Stub(sources=lambda c: remaining), http_get,
                               driver=driver)
    failed = {r.name: r.detail for r in results if not r.ok}
    assert stale_left in failed["rag docling: indexed files"]
    if remaining is ALL_DOCS:
        assert "rag naive: indexed files" not in failed


def test_rag_check_fails_on_missing_page(ctx):
    pages = {"/webhook/ragcheck/chunks": (404, "not found"),
             "/webhook/ragcheck/results": (200, "<h1>Evaluation results</h1>")}
    results, *_ = rag_check(ctx, pages=pages)
    failed = {r.name: r.detail for r in results if not r.ok}
    assert "404" in failed["rag page chunks"]


def test_rag_check_resets_even_when_everything_breaks(ctx):
    settings, store = ctx
    events = []
    provisioner = Stub(reset=lambda names: events.append("reset"))
    n8n = lambda: Stub(login=boom)
    results, _ = run_rag_check(settings, store, n8n, provisioner, Stub(), lambda url: (500, ""),
                               driver=FakeDriver(good_runs()))
    assert events[-1] == "reset"
    assert not any(r.ok for r in results if r.name.endswith("index + evaluate"))


def test_docs_without_stale_glob_matches_stale_docs():
    pattern = rag.DOCS_WITHOUT_STALE.removeprefix("/lab/docs/")
    globs = pattern.strip("{}").split(",")
    survivors = {d for d in RAG_DOCS if any(fnmatch.fnmatch(d, g) for g in globs)}
    assert survivors == RAG_DOCS - STALE_DOCS


# ---- check --share: 06 end to end, then parallel local-chat questions


class ShareDriver:
    WF_ASK = "06 Ask the Excel"

    def __init__(self, output="Das Maskottchen ist der Steinbock Bruno.", fail=None):
        self.output, self.fail, self.runs = output, fail, []

    def run(self, session, name, trigger="Start", timeout=1800, sleep=None):
        if self.fail:
            raise rag.RagError(self.fail)
        self.runs.append((name, trigger, timeout))
        return "E1"

    def node_output(self, session, execution_id, node):
        assert (execution_id, node) == ("E1", "Agent")
        return {"output": self.output}


def share(ctx, driver, litellm=None):
    settings, store = ctx
    n8n, good_litellm, _, _ = good_services()
    return run_share_check(settings, store, n8n, litellm or good_litellm, driver=driver)


def test_share_check_green_when_06_answers_from_the_file_and_parallel_chat_works(ctx):
    driver = ShareDriver()
    answer, parallel = share(ctx, driver)
    assert answer.ok and not answer.warn and "Bruno" in answer.detail
    assert driver.runs == [("06 Ask the Excel", "Start", 180)]
    assert parallel.ok and "8 parallel" in parallel.detail


def test_share_check_a_failed_06_run_is_a_red_line_and_the_parallel_check_still_runs(ctx):
    answer, parallel = share(ctx, ShareDriver(fail="Read Excel: file not found"))
    assert not answer.ok and "file not found" in answer.detail
    assert parallel.ok


def test_share_check_an_answer_without_the_fact_only_warns(ctx):
    answer, _ = share(ctx, ShareDriver(output="Das weiß ich nicht."))
    assert answer.ok and answer.warn and "Bruno" in answer.detail


def test_share_check_parallel_uses_the_local_model_and_eight_different_keys(ctx):
    settings, _ = ctx
    calls = []
    def chat(key, model, prompt):
        calls.append((key, model))
        return "ok"
    litellm = Stub(chat=chat)
    share(ctx, ShareDriver(), litellm)
    assert len(calls) == 8 and len({k for k, _ in calls}) == 8
    assert {m for _, m in calls} == {settings.local_chat_model}


def test_share_check_parallel_reports_failures(ctx):
    def chat(key, model, prompt):
        raise RuntimeError("ollama down")
    _, parallel = share(ctx, ShareDriver(), Stub(chat=chat))
    assert not parallel.ok and "8 failed" in parallel.detail and "ollama down" in parallel.detail


# ---- check --stress: 8 students at once through index, evaluate and 06


class StressSession:
    def __init__(self, driver):
        self.driver, self.email = driver, None

    def login(self, email, password):
        self.email = email


class StressDriver:
    WF_INDEX, WF_EVALUATE, WF_ASK = "01 Index documents", "04 Evaluate", "06 Ask the Excel"

    def __init__(self, fail_for=()):
        self.fail_for, self.calls = set(fail_for), []

    def run(self, session, name, trigger="Start", timeout=1800, sleep=None):
        self.calls.append((session.email, name, trigger))
        if (session.email, name) in self.fail_for:
            raise rag.RagError(f"{name} error: boom")
        return "E1"


class RecordingProvisioner:
    def __init__(self):
        self.reset_calls = []

    def reset(self, names):
        self.reset_calls.append(list(names))


def stress(ctx, driver, users=8, asks=3):
    settings, store = ctx
    prov = RecordingProvisioner()
    factory = lambda: StressSession(driver)
    return run_stress_check(settings, store, factory, prov, driver=driver, users=users, asks=asks), prov


def test_stress_runs_the_three_phases_for_eight_students_and_never_touches_ragcheck(ctx):
    driver = StressDriver()
    results, prov = stress(ctx, driver)
    assert [r.name for r in results] == ["stress: 01 Index documents (8 users)",
                                         "stress: 04 Evaluate, 9 questions each (8 users)",
                                         "stress: 06 Ask the Excel x3 (8 users)"]
    assert all(r.ok for r in results), [r.detail for r in results]
    emails = {c[0] for c in driver.calls}
    assert len(emails) == 8 and not any(e.startswith("ragcheck") for e in emails)
    per_workflow = {w: sum(1 for c in driver.calls if c[1] == w) for w in ("01 Index documents", "04 Evaluate", "06 Ask the Excel")}
    assert per_workflow == {"01 Index documents": 8, "04 Evaluate": 8, "06 Ask the Excel": 24}
    assert all(c[2] == "Start" for c in driver.calls if c[1] == "06 Ask the Excel")


def test_stress_resets_exactly_the_accounts_it_used_even_when_a_phase_fails(ctx):
    _, store = ctx
    first = store.accounts()[0]
    driver = StressDriver(fail_for={(first.email, "01 Index documents")})
    results, prov = stress(ctx, driver)
    assert not results[0].ok and "1 failed" in results[0].detail and "boom" in results[0].detail
    assert results[1].ok and results[2].ok  # the other phases still run
    assert len(prov.reset_calls) == 1 and len(prov.reset_calls[0]) == 8 and "ragcheck" not in prov.reset_calls[0]


def test_stress_a_worker_that_cannot_log_in_is_a_failure_not_a_crash(ctx):
    class BadSession(StressSession):
        def login(self, email, password):
            raise RuntimeError("429 rate limited")
    settings, store = ctx
    results = run_stress_check(settings, store, lambda: BadSession(StressDriver()), RecordingProvisioner(),
                               driver=StressDriver())
    assert all("8 failed" in r.detail for r in results)
    assert not results[0].ok and not results[1].ok
    assert results[2].ok and results[2].warn  # 06 uses the optional local model


def test_stress_a_failing_06_is_only_a_warning(ctx):
    first = ctx[1].accounts()[0]
    results, _ = stress(ctx, StressDriver(fail_for={(first.email, "06 Ask the Excel")}))
    assert results[2].ok and results[2].warn and "1 failed" in results[2].detail


def test_stress_detail_reports_timings(ctx):
    results, _ = stress(ctx, StressDriver())
    assert "median" in results[0].detail and "max" in results[0].detail
