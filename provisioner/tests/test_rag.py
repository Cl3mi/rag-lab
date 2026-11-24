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
