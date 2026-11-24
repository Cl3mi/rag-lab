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
    assert set(workflows()) >= {"00 Connection test", "01 Index documents"}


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
