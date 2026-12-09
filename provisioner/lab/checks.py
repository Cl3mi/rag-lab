"""Checks run from inside the Docker network: services, models, every account, load."""
import base64
import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable

from . import rag
from .accounts import CHECK_ACCOUNT, AccountStore
from .config import Settings
from .provision import CRED_LAB_AI, CRED_VECTOR_DB, WF_CHAT

CHECK_TEXT = "Wie hoch ist das Taggeld für eine Dienstreise nach Wien?"


@dataclass
class Result:
    name: str
    ok: bool
    detail: str = ""
    warn: bool = False  # ok, but worth a look (LLM-dependent checks); never counts as a failure


def _check(name: str, fn: Callable[[], str | None]) -> Result:
    try:
        return Result(name, True, fn() or "")
    except Exception as exc:  # every failure becomes a red line, never a crash
        return Result(name, False, str(exc))


def _expect(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def run_checks(settings: Settings, store: AccountStore, n8n_factory: Callable, litellm, vectordb,
               http_get: Callable[[str], tuple[int, str]]) -> list[Result]:
    results = [
        _check("n8n ready", lambda: _expect(n8n_factory().is_ready(), "not ready")),
        _check("litellm ready", lambda: _expect(litellm.is_ready(), "not ready")),
        _check("pgvector ready (extension installed)", lambda: _expect(vectordb.is_ready(), "not reachable or extension missing")),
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
        return [Result("chat models", False, str(exc))]
    if not models:
        return [Result("chat models", False, "no chat model configured in litellm/config.yaml")]
    return [_check(f"chat {model}", lambda m=model: _chat(litellm, api_key, m)) for model in models]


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
            litellm.chat(acc.litellm_key, settings.local_chat_model, "Antworte nur mit: ok")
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


SHARE_FACT = "bruno"  # the invented mascot in lab/share/Mitarbeiter-Fakten.xlsx; no model knows it
SHARE_PARALLEL = 8


def run_share_check(settings: Settings, store: AccountStore, n8n_factory: Callable, litellm,
                    driver=rag) -> list[Result]:
    """Workflow 06 end to end as ragcheck, then SHARE_PARALLEL simultaneous questions to the local model.

    A broken run FAILS; an answer that misses the fact only WARNS (LLM-dependent, like the RAG check)."""
    return [_share_answer(store, n8n_factory, driver), _share_parallel(settings, store, litellm)]


def _share_answer(store: AccountStore, n8n_factory: Callable, driver) -> Result:
    name = "06 answers from the shared file"
    acc = store.get(CHECK_ACCOUNT)
    try:
        session = n8n_factory()
        session.login(acc.email, acc.password)
        execution_id = driver.run(session, driver.WF_ASK, "Start", timeout=180)
        answer = str(driver.node_output(session, execution_id, "Agent").get("output", "")).replace("\n", " ")
    except Exception as exc:
        return Result(name, False, str(exc))
    if SHARE_FACT in answer.lower():
        return Result(name, True, answer[:60])
    return Result(name, True, f"expected 'Bruno', got {answer[:60]!r}", warn=True)


def _share_parallel(settings: Settings, store: AccountStore, litellm) -> Result:
    def one(acc) -> str | None:
        try:
            litellm.chat(acc.litellm_key, settings.local_chat_model, "Antworte nur mit: ok")
            return None
        except Exception as exc:
            return str(exc)

    accounts = store.accounts()[:SHARE_PARALLEL]
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=len(accounts)) as pool:
        errors = [e for e in pool.map(one, accounts) if e]
    detail = f"{len(accounts)} parallel questions in {time.monotonic() - started:.1f}s, {len(errors)} failed"
    if errors:
        detail += f" ({errors[0]})"
    return Result("local-chat parallel", not errors, detail)


STRESS_USERS = 8
STRESS_ASKS = 3


def run_stress_check(settings: Settings, store: AccountStore, n8n_factory: Callable, provisioner, driver=rag,
                     users: int = STRESS_USERS, asks: int = STRESS_ASKS,
                     log: Callable[[str], None] = lambda message: None) -> list[Result]:
    """`users` students work at the same time, like in the lecture: all index the documents (Docling, embeddings,
    pgvector), then all run 04 Evaluate (9 questions each through 02 Chat and the LLM), then all ask 06 `asks` times.

    Uses the first student/tutor accounts (never ragcheck) and RESETS them at the end: run it before the course."""
    accounts = [acc for acc in store.accounts() if acc.name != CHECK_ACCOUNT][:users]
    phases = [
        (f"stress: 01 Index documents ({len(accounts)} users)",
         lambda session: driver.run(session, driver.WF_INDEX, timeout=1800)),
        (f"stress: 04 Evaluate, 9 questions each ({len(accounts)} users)",
         lambda session: driver.run(session, driver.WF_EVALUATE, timeout=1800)),
        (f"stress: 06 Ask the Excel x{asks} ({len(accounts)} users)",
         lambda session: [driver.run(session, driver.WF_ASK, "Start", timeout=300) for _ in range(asks)]),
    ]
    results = []
    try:
        for name, action in phases:
            log(f"{name} ...")
            result = _stress_phase(name, accounts, n8n_factory, action)
            if not result.ok and "06 Ask" in name:  # the local model is optional on a one-GPU tower
                result = Result(result.name, True, f"{result.detail} (local model is optional)", warn=True)
            results.append(result)
    finally:
        log("stress: resetting the accounts it used ...")
        provisioner.reset([acc.name for acc in accounts])
    return results


def _stress_phase(name: str, accounts: list, n8n_factory: Callable, action: Callable) -> Result:
    def one(acc) -> tuple[float, str | None]:
        started = time.monotonic()
        try:
            session = n8n_factory()
            session.login(acc.email, acc.password)
            action(session)
            return time.monotonic() - started, None
        except Exception as exc:  # a failing student is a red line, never a crash of the whole phase
            return time.monotonic() - started, f"{acc.name}: {exc}"

    with ThreadPoolExecutor(max_workers=len(accounts)) as pool:
        outcomes = list(pool.map(one, accounts))
    seconds = sorted(s for s, _ in outcomes)
    errors = [e for _, e in outcomes if e]
    detail = f"median {seconds[len(seconds) // 2]:.0f}s, max {seconds[-1]:.0f}s, {len(errors)} failed"
    if errors:
        detail += f" ({errors[0]})"
    return Result(name, not errors, detail)


def format_results(results: list[Result]) -> str:
    def status(r: Result) -> str:
        return "FAIL" if not r.ok else "WARN" if r.warn else "PASS"
    lines = [f"{status(r)}  {r.name}" + (f"  - {r.detail}" if r.detail else "") for r in results]
    failed = sum(not r.ok for r in results)
    warned = sum(r.ok and r.warn for r in results)
    lines.append("")
    if failed:
        lines.append(f"{failed} of {len(results)} checks failed.")
    elif warned:
        lines.append(f"All checks passed ({warned} warning{'s' if warned > 1 else ''}).")
    else:
        lines.append("All checks passed.")
    return "\n".join(lines)


# ---- RAG regression on the hidden check account (check.sh --rag) ----

RAG_DOCS = frozenset({"IT-Leitfaden_2025.pdf", "IT-Leitfaden_2021.pdf",
                      "Mitarbeiterhandbuch_2025.pdf", "Mitarbeiterhandbuch_2022.pdf",
                      "Projekt-Wissensdatenbank.xlsx",
                      "Reisekosten-Richtlinie_2023.pdf", "Reisekosten-Richtlinie_2025.pdf"})
STALE_DOCS = frozenset({"Reisekosten-Richtlinie_2023.pdf", "Mitarbeiterhandbuch_2022.pdf",
                        "IT-Leitfaden_2021.pdf"})
RAG_STATES = {  # spec §11; the run label in 04 Evaluate is the state name
    "naive": {},
    "simple+fixes": {"index_enable": ["Remove boilerplate", "Format fix", "Rows as records"],
                     "chat_enable": ["Score threshold", "Strict prompt"], "exclude_stale": True},
    "docling": {"index_enable": ["Use Docling", "Rows as records"],
                "chat_enable": ["Score threshold", "Strict prompt"], "exclude_stale": True},
}
NAIVE = "naive"
FIXED_STATES = [s for s in RAG_STATES if s != NAIVE]
RAG_PAGES = {"chunks": "Chunk inspector", "results": "Evaluation results"}


def run_rag_check(settings: Settings, store: AccountStore, n8n_factory: Callable, provisioner, vectordb,
                  http_get: Callable[[str], tuple[int, str]], driver=rag,
                  log: Callable[[str], None] = lambda message: None) -> tuple[list[Result], str]:
    """Drives ragcheck through the three states of spec §11 and asserts the expected effects.

    Returns the results and a metrics table (one row per state) for the README.
    Deterministic checks FAIL; LLM-dependent checks only WARN. ragcheck is reset before each state and at the end.
    """
    acc = store.get(CHECK_ACCOUNT)
    results: list[Result] = []
    runs: dict[str, dict] = {}
    try:
        for state, config in RAG_STATES.items():
            log(f"rag: {state} ...")
            started = time.monotonic()
            try:
                run_, sources = _rag_state(acc, state, config, n8n_factory, provisioner, vectordb, driver)
            except Exception as exc:  # a broken state is a red line; the next state still runs
                results.append(Result(f"rag {state}: index + evaluate", False, str(exc)))
                continue
            seconds = time.monotonic() - started
            runs[state] = {**run_, "seconds": seconds}
            results.append(Result(f"rag {state}: index + evaluate", True, f"{seconds:.0f}s"))
            expected = RAG_DOCS - STALE_DOCS if config.get("exclude_stale") else RAG_DOCS
            results.append(_check(f"rag {state}: indexed files", lambda e=expected, s=sources: _same_files(e, s)))
        results.extend(_rag_assertions(runs))
        for page, heading in RAG_PAGES.items():
            results.append(_check(f"rag page {page}", lambda p=page, h=heading: _page(settings, http_get, acc.name, p, h)))
    finally:
        log("rag: resetting ragcheck ...")
        provisioner.reset([CHECK_ACCOUNT])
    return results, rag_summary(runs)


def _rag_state(acc, state: str, config: dict, n8n_factory, provisioner, vectordb, driver) -> tuple[dict, set[str]]:
    provisioner.reset([CHECK_ACCOUNT])
    session = n8n_factory()
    session.login(acc.email, acc.password)
    files = {"Read files": {"fileSelector": rag.DOCS_WITHOUT_STALE}} if config.get("exclude_stale") else None
    driver.configure(session, rag.WF_INDEX, enable=config.get("index_enable", ()), parameters=files)
    driver.configure(session, WF_CHAT, enable=config.get("chat_enable", ()))
    driver.set_run_label(session, state)
    driver.run(session, rag.WF_INDEX)
    driver.run(session, rag.WF_EVALUATE)
    run_ = driver.latest_run(session)
    if run_.get("label") not in (None, state):
        raise RuntimeError(f'latest saved run is "{run_.get("label")}", expected "{state}"')
    return run_, vectordb.sources(acc.schema)


def _same_files(expected: frozenset[str], found: set[str]) -> str:
    missing, extra = sorted(expected - found), sorted(found - expected)
    _expect(not missing and not extra,
            "; ".join(filter(None, [missing and f"missing: {', '.join(missing)}",
                                    extra and f"unexpected: {', '.join(extra)}"])))
    return f"{len(found)} files"


def _page(settings: Settings, http_get, account: str, page: str, heading: str) -> str:
    status, body = http_get(f"{settings.n8n_url}/webhook/{account}/{page}")
    _expect(status == 200, f"HTTP {status}")
    _expect(heading in body, f'heading "{heading}" missing')
    return "200"


def _count(run_: dict, key: str) -> tuple[int, int]:
    """(true, total) of a per-question field; hit counts only answerable questions (hit is null for q09)."""
    values = [d[key] for d in run_["details"] if d.get(key) is not None]
    return sum(bool(v) for v in values), len(values)


def _question(run_: dict, qid: str) -> dict:
    found = next((d for d in run_["details"] if d["id"] == qid), None)
    _expect(found is not None, f"{qid} missing from the run")
    return found


def _rag_assertions(runs: dict[str, dict]) -> list[Result]:
    def need(state: str) -> dict:
        _expect(state in runs, f"no {state} run to compare with")
        return runs[state]

    def q05(state: str, should_hit: bool) -> str:
        q = _question(need(state), "q05")
        _expect(q["hit"] is should_hit, f'q05 top-1 is {q.get("top_source")}')
        return f'top-1 {q.get("top_source")}'

    def noise(state: str) -> str:
        fixed, naive = need(state)["context_noise"], need(NAIVE)["context_noise"]
        _expect(fixed < 0.5 * naive, f"{fixed:.3f}, naive {naive:.3f}")
        return f"{fixed:.3f} vs naive {naive:.3f}"

    def hits(state: str) -> str:
        (fixed, total), (naive, _) = _count(need(state), "hit"), _count(need(NAIVE), "hit")
        _expect(fixed * 8 >= 7 * total and fixed > naive, f"{fixed}/{total}, naive {naive}/{total}")
        return f"{fixed}/{total} vs naive {naive}/{total}"

    def naive_ceiling() -> str:
        naive, total = _count(need(NAIVE), "hit")
        _expect(naive * 8 <= 3 * total, f"{naive}/{total}")
        return f"{naive}/{total}"

    results = [
        _check(f"rag {NAIVE}: q05 top-1 miss (2023 file wins)", lambda: q05(NAIVE, False)),
        _check(f"rag {NAIVE}: top-1 hit rate <= 3/8", lambda: naive_ceiling()),
    ]
    for state in FIXED_STATES:
        results += [
            _check(f"rag {state}: q05 top-1 hit", lambda s=state: q05(s, True)),
            _check(f"rag {state}: context noise < 1/2 naive", lambda s=state: noise(s)),
            _check(f"rag {state}: top-1 hit rate >= 7/8 and > naive", lambda s=state: hits(s)),
        ]
        if state not in runs:
            continue  # the LLM warnings need the run; its absence is already a FAIL above
        run_, naive = runs[state], runs.get(NAIVE)
        correct, total = _count(run_, "correct")
        results.append(_warn(f"rag {state}: correctness >= 7/9", correct * 9 >= 7 * total, f"{correct}/{total}"))
        q09 = next((d for d in run_["details"] if d["id"] == "q09"), {})
        results.append(_warn(f"rag {state}: q09 abstains", q09.get("correct") is True,
                             "abstained" if q09.get("correct") else f'answered: {str(q09.get("answer", ""))[:80]!r}'))
        if naive:
            fixed_f, naive_f = run_["faithfulness"], naive["faithfulness"]
            results.append(_warn(f"rag {state}: faithfulness >= naive", fixed_f >= naive_f,
                                 f"{fixed_f:.2f} vs naive {naive_f:.2f}"))
    return results


def _warn(name: str, condition: bool, detail: str) -> Result:
    return Result(name, True, detail, warn=not condition)


def rag_summary(runs: dict[str, dict]) -> str:
    """One row per state: the four metrics of the results page, top-1 misses and runtime."""
    lines = [f"{'state':<14} {'top-1 hit':>9} {'correct':>8} {'faithful':>9} {'noise':>6}  {'time':>5}  top-1 misses"]
    for state in RAG_STATES:
        if state not in runs:
            lines.append(f"{state:<14} (no run)")
            continue
        r = runs[state]
        hit, answerable = _count(r, "hit")
        correct, total = _count(r, "correct")
        faithful, _ = _count(r, "faithful")
        misses = [f'{d["id"]} ({d.get("top_source")})' for d in r["details"] if d.get("hit") is False]
        lines.append(f"{state:<14} {f'{hit}/{answerable}':>9} {f'{correct}/{total}':>8} {f'{faithful}/{total}':>9} "
                     f"{r['context_noise']:>6.3f}  {r.get('seconds', 0):>4.0f}s  {', '.join(misses) or '-'}")
    return "\n".join(lines)
