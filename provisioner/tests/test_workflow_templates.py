"""Structural rules for the shipped workflow templates (spec §4-§8, §11)."""
import json
from pathlib import Path

import pytest

from lab.templates import load_code, load_templates, render

ROOT = Path(__file__).resolve().parents[2] / "workflows"
if not ROOT.exists():  # inside the container, workflows/ is mounted at /workflows
    ROOT = Path("/workflows")

VALUES = {"__LAB_AI_CRED_ID__": "c1", "__VECTOR_DB_CRED_ID__": "c2", "__COLLECTION__": "student03",
          "__ACCOUNT__": "student03", "__LITELLM_URL__": "http://litellm:4000", "__QDRANT_URL__": "http://qdrant:6333",
          "__EMBED_MODEL__": "embed-bge-m3", "__CHAT_MODEL__": "uni-gpt", "__DOCLING_URL__": "http://docling:5001",
          "__RUNS_TABLE_ID__": "t1", "__CHAT_WORKFLOW_ID__": "w2", "__GOLDEN_SET__": "[]"}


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
    assert "student03" in json.dumps(n["Store in Qdrant"]["parameters"])
    assert "student03" in json.dumps(n["Clear collection"]["parameters"])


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
    assert "student03" in n["Search"]["parameters"]["url"]
    assert "limit: 5" in n["Search"]["parameters"]["jsonBody"]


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
    assert "collections/student03/points/scroll" in read["parameters"]["url"]
    assert read["parameters"]["options"]["response"]["response"]["neverError"] is True


def test_results_page_reads_the_runs_table_and_survives_an_empty_table():
    read = nodes("05 Results")["Read runs"]
    assert read["parameters"]["dataTableId"]["value"] == "t1"
    assert read["alwaysOutputData"] is True
