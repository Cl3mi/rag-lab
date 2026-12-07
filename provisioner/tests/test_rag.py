import pytest

from lab import rag


class Session:
    def __init__(self, statuses):
        self.workflows = {"W1": {"id": "W1", "name": "01 Index documents", "versionId": "v1", "connections": {},
                                 "nodes": [{"name": "Format fix", "disabled": True, "parameters": {}},
                                           {"name": "Read files", "parameters": {"fileSelector": "/lab/docs/*"}}]}}
        self.saved = None
        self.statuses = list(statuses)

    def list_workflows(self):
        return [{"id": i, "name": w["name"]} for i, w in self.workflows.items()]

    def get_workflow(self, wid):
        return self.workflows[wid]

    def update_workflow(self, wid, wf):
        self.saved = wf

    def run_workflow(self, wid, trigger):
        return "E1"

    def get_execution(self, eid):
        status = self.statuses.pop(0)
        data = '[{"resultData":"1"},{"error":"2","lastNodeExecuted":"3"},{"message":"4"},"Search","boom"]'
        return {"status": status, "data": data}


def test_configure_switches_nodes_and_parameters():
    s = Session([])
    rag.configure(s, "01 Index documents", enable=["Format fix"], parameters={"Read files": {"fileSelector": "/x"}})
    nodes = {n["name"]: n for n in s.saved["nodes"]}
    assert nodes["Format fix"]["disabled"] is False
    assert nodes["Read files"]["parameters"]["fileSelector"] == "/x"


def test_configure_rejects_unknown_nodes():
    with pytest.raises(rag.RagError, match="Nope"):
        rag.configure(Session([]), "01 Index documents", enable=["Nope"])


def test_run_waits_and_reports_errors():
    assert rag.run(Session(["running", "success"]), "01 Index documents", sleep=lambda s: None) == "E1"
    with pytest.raises(rag.RagError, match="Search: boom"):
        rag.run(Session(["error"]), "01 Index documents", sleep=lambda s: None)


class RunsSession:
    def __init__(self, rows):
        self.rows = rows

    def personal_project_id(self):
        return "P"

    def list_data_tables(self, project):
        return [{"id": "T", "name": rag.TABLE_RUNS}]

    def list_data_table_rows(self, project, table):
        return self.rows


def test_latest_run_picks_newest_skips_null_and_parses_details():
    rows = [{"run_at": "2026-01-01T10:00:00Z", "details": '{"a": 1}'},
            {"run_at": None, "details": "{}"},
            {"run_at": "2026-01-02T10:00:00Z", "details": '{"a": 2}'},
            {"details": "{}"}]
    result = rag.latest_run(RunsSession(rows))
    assert result["details"] == {"a": 2} and result["run_at"].startswith("2026-01-02")


@pytest.mark.parametrize("rows", [[], [{"run_at": None, "details": "{}"}]])
def test_latest_run_raises_without_a_dated_run(rows):
    with pytest.raises(rag.RagError, match="no evaluation run saved"):
        rag.latest_run(RunsSession(rows))


def test_set_run_label_changes_only_the_value():
    s = Session([])
    s.workflows["W4"] = {"id": "W4", "name": "04 Evaluate", "nodes": [{"name": "Run label", "parameters": {
        "assignments": {"assignments": [{"id": "a1", "name": "label", "value": "naive", "type": "string"}]},
        "options": {}}}]}
    rag.set_run_label(s, "docling")
    params = s.saved["nodes"][0]["parameters"]
    assert params["assignments"]["assignments"] == [{"id": "a1", "name": "label", "value": "docling", "type": "string"}]
    assert params["options"] == {}


def test_node_output_reads_the_first_item_of_a_node(monkeypatch):
    data = {"resultData": {"runData": {"Agent": [{"data": {"main": [[{"json": {"output": "Bruno"}}]]}}]}}}
    monkeypatch.setattr(rag, "parse", lambda raw: data)
    session = Session(["success"])
    assert rag.node_output(session, "E1", "Agent") == {"output": "Bruno"}
    with pytest.raises(rag.RagError, match="Facts"):
        rag.node_output(Session(["success"]), "E1", "Facts")
