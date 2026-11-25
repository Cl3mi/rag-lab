import json

import pytest

from lab.templates import TemplateError, code_placeholder, load_code, load_golden_set, load_templates, render

TEMPLATE = json.dumps({
    "name": "Demo",
    "id": "drop-me",
    "active": False,
    "nodes": [{"name": "Q", "parameters": {"collection": "__COLLECTION__"},
               "credentials": {"openAiApi": {"id": "__LAB_AI_CRED_ID__", "name": "Lab AI"}}}],
    "connections": {},
    "settings": {},
})


def test_render_replaces_placeholders_and_keeps_only_api_fields():
    wf = render(TEMPLATE, {"__COLLECTION__": "student03", "__LAB_AI_CRED_ID__": "c1"})
    assert set(wf) == {"name", "nodes", "connections", "settings"}
    assert wf["nodes"][0]["parameters"]["collection"] == "student03"
    assert wf["nodes"][0]["credentials"]["openAiApi"]["id"] == "c1"


def test_render_fails_on_leftover_placeholder():
    with pytest.raises(TemplateError, match="__LAB_AI_CRED_ID__"):
        render(TEMPLATE, {"__COLLECTION__": "x"})


def test_load_templates_sorted_by_filename(tmp_path):
    (tmp_path / "10-b.json").write_text("{}")
    (tmp_path / "00-a.json").write_text("{}")
    (tmp_path / "notes.txt").write_text("ignored")
    assert [name for name, _ in load_templates(tmp_path)] == ["00-a.json", "10-b.json"]


def test_shipped_connection_test_template_renders():
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "workflows" / "00-connection-test.json"
    if not path.exists():  # inside the container, workflows/ is mounted at /workflows
        path = Path("/workflows/00-connection-test.json")
    values = {"__LAB_AI_CRED_ID__": "c1", "__VECTOR_DB_CRED_ID__": "c2", "__COLLECTION__": "s", "__ACCOUNT__": "s",
              "__LITELLM_URL__": "http://litellm:4000", "__QDRANT_URL__": "http://qdrant:6333",
              "__EMBED_MODEL__": "embed-bge-m3"}
    wf = render(path.read_text(), values)
    assert wf["name"] == "00 Connection test"


def test_render_json_escapes_substituted_values():
    wf = render(TEMPLATE, {"__COLLECTION__": 'a"b\\c', "__LAB_AI_CRED_ID__": "c1"})
    assert wf["nodes"][0]["parameters"]["collection"] == 'a"b\\c'


def test_load_code_maps_files_to_placeholders_and_resolves_includes(tmp_path):
    code = tmp_path / "code"
    code.mkdir()
    (code / "shared.js").write_text("const X = 1;")
    (code / "format-fix.js").write_text("// @include shared.js\nreturn X;")
    loaded = load_code(tmp_path)
    assert loaded["__CODE_FORMAT_FIX__"] == "const X = 1;\nreturn X;"
    assert code_placeholder("rows-as-records.js") == "__CODE_ROWS_AS_RECORDS__"


def test_code_files_must_not_contain_placeholders(tmp_path):
    (tmp_path / "code").mkdir()
    (tmp_path / "code" / "bad.js").write_text('const m = "__CHAT_MODEL__";')
    with pytest.raises(TemplateError, match="bad.js"):
        load_code(tmp_path)


def test_load_golden_set_drops_instructor_fields(tmp_path):
    path = tmp_path / "golden.yaml"
    path.write_text("- id: q01\n  question: Wie?\n  source_file: A.pdf\n  expected_keywords: ['3']\n"
                    "  answer_marker: bis\n  problem: boilerplate\n  naive_behaviour: x\n  fixed_behaviour: y\n")
    assert load_golden_set(path) == [{"id": "q01", "question": "Wie?", "source_file": "A.pdf",
                                      "expected_keywords": ["3"], "answer_marker": "bis"}]
