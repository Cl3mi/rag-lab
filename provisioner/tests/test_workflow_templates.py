"""Structural rules for the shipped workflow templates (spec §4-§8, §11)."""
import json
from pathlib import Path

import pytest

from lab.templates import load_code, load_golden_set, load_templates, render

ROOT = Path(__file__).resolve().parents[2] / "workflows"
if not ROOT.exists():  # inside the container, workflows/ is mounted at /workflows
    ROOT = Path("/workflows")
GOLDEN = ROOT.parent / "corpus" / "golden-set.yaml"
if not GOLDEN.exists():  # inside the container, the golden set is mounted at /golden-set.yaml
    GOLDEN = Path("/golden-set.yaml")

VALUES = {"__LAB_AI_CRED_ID__": "c1", "__VECTOR_DB_CRED_ID__": "c2", "__COLLECTION__": "student03",
          "__ACCOUNT__": "student03", "__LITELLM_URL__": "http://litellm:4000", "__TABLE__": "chunks",
          "__EMBED_MODEL__": "embed-bge-m3", "__CHAT_MODEL__": "uni-gpt", "__DOCLING_URL__": "http://docling:5001",
          "__RUNS_TABLE_ID__": "t1", "__CHAT_WORKFLOW_ID__": "w2", "__GOLDEN_SET__": "[]",
          "__LOCAL_CHAT_MODEL__": "local-chat"}


def workflows():
    values = {**VALUES, **load_code(ROOT)}
    return {wf["name"]: wf for wf in (render(text, values) for _, text in load_templates(ROOT))}


def nodes(name):
    return {n["name"]: n for n in workflows()[name]["nodes"]}


def test_all_templates_render():
    assert set(workflows()) >= {"00 Connection test", "01 Index documents", "02 Chat"}


@pytest.mark.parametrize("node", ["Use Docling", "Remove boilerplate", "Format fix", "Rows as records"])
def test_index_fixes_start_disabled(node):
    assert nodes("01 Index documents")[node].get("disabled") is True


def test_index_always_on_nodes_are_enabled():
    for name, node in nodes("01 Index documents").items():
        if name not in {"Use Docling", "Remove boilerplate", "Format fix", "Rows as records"}:
            assert not node.get("disabled"), name


def test_index_reads_all_documents_and_uses_the_account_collection():
    n = nodes("01 Index documents")
    assert "/lab/docs/*" in json.dumps(n["Read files"]["parameters"])
    assert n["Store in pgvector"]["parameters"]["tableName"] == "chunks"
    assert 'DROP TABLE IF EXISTS "chunks"' in n["Clear collection"]["parameters"]["query"]


def test_index_wiring_order():
    conns = workflows()["01 Index documents"]["connections"]
    follows = lambda a: [c["node"] for out in conns[a]["main"] for c in out]
    assert follows("Pick text") == ["Remove boilerplate"]
    assert follows("Remove boilerplate") == ["Format fix"]
    assert follows("Rows as records") == ["Sheet to text"]


CHAT_FIXES = {"Score threshold", "Strict prompt"}


@pytest.mark.parametrize("node", sorted(CHAT_FIXES))
def test_chat_fixes_start_disabled(node):
    assert nodes("02 Chat")[node].get("disabled") is True


def test_chat_always_on_nodes_are_enabled():
    for name, node in nodes("02 Chat").items():
        if name not in CHAT_FIXES:
            assert not node.get("disabled"), name


def test_chat_score_threshold_always_outputs_data():
    # An empty context must still reach "Build prompt" and "Answer".
    assert nodes("02 Chat")["Score threshold"].get("alwaysOutputData") is True


def test_chat_uses_the_account_models_and_collection():
    n = nodes("02 Chat")
    assert "embed-bge-m3" in n["Embed question"]["parameters"]["jsonBody"]
    assert "uni-gpt" in n["LLM"]["parameters"]["jsonBody"]
    q = n["Search"]["parameters"]["query"]
    assert '"chunks"' in q and "<=>" in q and "LIMIT 5" in q


def test_chat_strict_prompt_keeps_the_other_fields():
    params = nodes("02 Chat")["Strict prompt"]["parameters"]
    assert params["includeOtherFields"] is True
    assert [a["name"] for a in params["assignments"]["assignments"]] == ["system_prompt"]


def test_chat_wiring_order():
    conns = workflows()["02 Chat"]["connections"]
    follows = lambda a: [c["node"] for out in conns[a]["main"] for c in out]
    assert follows("Chat") == ["Question"]
    assert follows("When called by Evaluate") == ["Question"]
    chain = ["Question", "Embed question", "Search", "Retrieved chunks", "Score threshold", "Build prompt",
             "Strict prompt", "LLM", "Answer"]
    for a, b in zip(chain, chain[1:]):
        assert follows(a) == [b]


@pytest.mark.parametrize("name,slug", [("03 Chunk inspector", "chunks"), ("05 Results", "results")])
def test_page_workflows_are_webhooks_without_sub_workflows(name, slug):
    n = nodes(name)
    hook = n["Open page"]
    assert hook["parameters"]["path"] == f"student03/{slug}"
    assert hook["webhookId"] == f"student03-{slug}"
    assert hook["parameters"]["httpMethod"] == "GET"
    assert hook["parameters"]["responseMode"] == "responseNode"
    assert not [x for x in n.values() if x["type"] == "n8n-nodes-base.executeWorkflow"]
    assert "text/html" in json.dumps(n["Show page"]["parameters"])
    assert not any(x.get("disabled") for x in n.values())


def test_chunks_page_reads_the_account_collection():
    read = nodes("03 Chunk inspector")["Read chunks"]
    assert '"chunks"' in read["parameters"]["query"]
    assert read["onError"] == "continueRegularOutput" and read["alwaysOutputData"] is True


def test_results_page_reads_the_runs_table_and_survives_an_empty_table():
    read = nodes("05 Results")["Read runs"]
    assert read["parameters"]["dataTableId"]["value"] == "t1"
    assert read["alwaysOutputData"] is True


def evaluate_nodes():
    golden = json.dumps(load_golden_set(GOLDEN), ensure_ascii=False)
    values = {**VALUES, **load_code(ROOT), "__GOLDEN_SET__": golden}
    (wf,) = [w for w in (render(text, values) for _, text in load_templates(ROOT)) if w["name"] == "04 Evaluate"]
    return wf, {n["name"]: n for n in wf["nodes"]}


def test_evaluate_calls_the_chat_workflow_once_per_question_and_waits():
    params = evaluate_nodes()[1]["Call Chat"]["parameters"]
    assert params["workflowId"]["value"] == "w2"
    assert params["mode"] == "each"
    assert params["options"].get("waitForSubWorkflow", True) is True


def test_evaluate_saves_to_the_runs_table():
    params = evaluate_nodes()[1]["Save run"]["parameters"]
    assert params["operation"] == "insert"
    assert params["dataTableId"]["value"] == "t1"
    assert params["columns"]["mappingMode"] == "autoMapInputData"


def test_evaluate_golden_set_is_rendered_without_instructor_notes():
    code = evaluate_nodes()[1]["Golden set"]["parameters"]["jsCode"]
    for qid in [f"q0{i}" for i in range(1, 10)]:
        assert f'"id": "{qid}"' in code
    assert "Home-Office" in code
    for field in ("problem", "naive_behaviour", "fixed_behaviour"):
        assert f'"{field}"' not in code


def test_evaluate_uses_the_account_model_and_has_no_fixes():
    _, n = evaluate_nodes()
    assert "uni-gpt" in n["Judge"]["parameters"]["jsonBody"]
    assert not any(x.get("disabled") for x in n.values())


def test_evaluate_wiring_order():
    conns = evaluate_nodes()[0]["connections"]
    follows = lambda a: [(c["node"], c["index"]) for out in conns[a]["main"] for c in out]
    assert follows("Golden set") == [("Call Chat", 0), ("Add question", 1)]
    assert follows("Call Chat") == [("Add question", 0)]
    chain = ["Start", "Run label", "Golden set"]
    chain2 = ["Add question", "Score question", "Judge request", "Judge", "Summarise run", "Save run"]
    for seq in (chain, chain2):
        for a, b in zip(seq, seq[1:]):
            assert follows(a)[0] == (b, 0)
    assert len(follows("Judge")) == 1  # no merge before "Summarise run": it reads "Score question" by position


# ---- guard tests for review findings ----

import re

NODE_BOX = 100


def evaluate_rendered():
    return evaluate_nodes()[0]


def rendered_workflows_full():
    wfs = dict(workflows())
    wfs["04 Evaluate"] = evaluate_rendered()
    return wfs


def sticky_notes(wf):
    return [n for n in wf["nodes"] if n["type"] == "n8n-nodes-base.stickyNote"]


def test_no_sticky_note_mentions_the_2023_document():
    for name, wf in rendered_workflows_full().items():
        for note in sticky_notes(wf):
            text = note["parameters"]["content"].lower()
            for word in ("2023", "outdated", "old version", "duplicate"):
                assert word not in text, (name, note["name"], word)


def test_code_nodes_reference_existing_nodes():
    for name, wf in rendered_workflows_full().items():
        names = {n["name"] for n in wf["nodes"]}
        for node in wf["nodes"]:
            code = node["parameters"].get("jsCode")
            if not code:
                continue
            for ref in re.findall(r"""\$\(\s*(?:"([^"]+)"|'([^']+)')\s*\)""", code):
                target = ref[0] or ref[1]
                assert target in names, (name, node["name"], target)


def test_index_has_the_vector_store_sub_connections():
    conns = workflows()["01 Index documents"]["connections"]
    kinds = {kind for out in conns.values() for kind in out}
    assert {"ai_embedding", "ai_document", "ai_textSplitter"} <= kinds
    assert conns["Embeddings"]["ai_embedding"][0][0]["node"] == "Store in pgvector"
    assert conns["Data loader"]["ai_document"][0][0]["node"] == "Store in pgvector"
    assert conns["Text splitter"]["ai_textSplitter"][0][0]["node"] == "Data loader"


def test_score_threshold_note_matches_the_filter_value():
    n = nodes("02 Chat")
    right = json.dumps(n["Score threshold"]["parameters"]["conditions"])
    value = re.search(r'"rightValue": ([0-9.]+)', right).group(1)
    assert value in n["Note: Score threshold"]["parameters"]["content"]


def test_chat_search_does_not_error_on_a_missing_collection():
    search = nodes("02 Chat")["Search"]
    assert search["onError"] == "continueRegularOutput" and search["alwaysOutputData"] is True


def test_no_workflow_mentions_qdrant():
    for name, wf in workflows().items():
        assert "qdrant" not in json.dumps(wf).lower(), name


def test_chat_search_passes_the_embedding_as_a_single_array_element():
    repl = nodes("02 Chat")["Search"]["parameters"]["options"]["queryReplacement"]
    assert repl.startswith("={{ [") and "JSON.stringify" in repl


def overlaps(note, node):
    nx, ny = node["position"]
    sx, sy = note["position"]
    sw, sh = note["parameters"]["width"], note["parameters"]["height"]
    return sx < nx + NODE_BOX and nx < sx + sw and sy < ny + NODE_BOX and ny < sy + sh


def test_overlap_helper_detects_overlap():
    note = {"position": [0, 0], "parameters": {"width": 100, "height": 100}}
    assert overlaps(note, {"position": [50, 50]})
    assert not overlaps(note, {"position": [100, 0]})
    assert not overlaps(note, {"position": [0, 120]})


def test_no_sticky_note_covers_a_node():
    for name, wf in rendered_workflows_full().items():
        others = [n for n in wf["nodes"] if n["type"] != "n8n-nodes-base.stickyNote"]
        for note in sticky_notes(wf):
            for node in others:
                assert not overlaps(note, node), (name, note["name"], node["name"])


def test_pages_wire_in_the_clippy_helper():
    # Both webhook pages embed the Clippy mascot (via the shared @include clippy.js) so students
    # get a next-step nudge when they open the page in a browser.
    for name in ("03 Chunk inspector", "05 Results"):
        code = nodes(name)["Build page"]["parameters"]["jsCode"]
        assert 'class="clippy"' in code and "clippy-pin" in code, name


# ---- 06 Ask the Excel (spec section C)

ASK = "06 Ask the Excel"


def test_ask_the_excel_reads_only_the_shared_file():
    ns = nodes(ASK)
    read = ns["Read Excel"]
    assert read["parameters"]["fileSelector"] == "/lab/share/Mitarbeiter-Fakten.xlsx"
    assert read.get("executeOnce") is True
    assert "/lab/docs" not in json.dumps(workflows()[ASK])  # never indexed with the RAG documents


def test_ask_the_excel_both_triggers_feed_the_question():
    conns = workflows()[ASK]["connections"]
    assert [t["node"] for t in conns["Chat"]["main"][0]] == ["Question"]
    assert [t["node"] for t in conns["Start"]["main"][0]] == ["Question"]
    chain = ["Question", "Read Excel", "Excel to rows", "Facts", "Agent"]
    for a, b in zip(chain, chain[1:]):
        assert [t["node"] for t in conns[a]["main"][0]] == [b]


def test_ask_the_excel_agent_uses_the_local_model_deterministically():
    wf = workflows()[ASK]
    ns = nodes(ASK)
    link = wf["connections"]["Local LLM"]["ai_languageModel"][0][0]
    assert link["node"] == "Agent"
    llm = ns["Local LLM"]
    assert llm["typeVersion"] == 1.2  # 1.3 defaults to the Responses API, which LiteLLM/Ollama do not serve
    assert llm["parameters"]["model"]["value"] == "local-chat"
    assert llm["parameters"]["options"]["temperature"] == 0
    assert llm["credentials"]["openAiApi"]["id"] == "c1"
    agent = ns["Agent"]
    assert agent["retryOnFail"] is True and agent["maxTries"] == 3
    system = agent["parameters"]["options"]["systemMessage"]
    assert "Das weiß ich nicht" in system and "{{ $json.facts }}" in system


def test_ask_the_excel_local_model_name_comes_from_the_setting():
    values = {**VALUES, "__LOCAL_CHAT_MODEL__": "lc2", **load_code(ROOT)}
    wf = next(render(text, values) for _, text in load_templates(ROOT) if '"06 Ask the Excel"' in text)
    llm = next(n for n in wf["nodes"] if n["name"] == "Local LLM")
    assert llm["parameters"]["model"]["value"] == "lc2"
