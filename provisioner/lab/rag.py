"""Drives an account's RAG workflows over n8n's REST API: switch fixes, run, read results."""
import json
import time

from .flatted import parse
from .provision import TABLE_RUNS, WF_CHAT

WF_INDEX = "01 Index documents"
WF_EVALUATE = "04 Evaluate"
WF_ASK = "06 Ask the Excel"
INDEX_FIXES = ("Remove boilerplate", "Format fix", "Rows as records", "Use Docling")
CHAT_FIXES = ("Score threshold", "Strict prompt")
DOCS_ALL = "/lab/docs/*"
# n8n 2.48 globs with fast-glob without extglob ("!(…)" never matches) and escapes [ ] ( ) by default,
# so a brace list is the exclusion that works with the node's default options (verified in Task 13).
# It keeps the Project DB and everything from 2025, dropping all three stale twins
# (*_2023*, Mitarbeiterhandbuch_2022, IT-Leitfaden_2021).
# The instructor shows students this pattern.
DOCS_WITHOUT_STALE = "/lab/docs/{Projekt-*,*_2025*}"
RUNNING = {"new", "running", "waiting"}


class RagError(RuntimeError):
    pass


def workflow_id(session, name: str) -> str:
    for wf in session.list_workflows():
        if wf["name"] == name:
            return wf["id"]
    raise RagError(f'workflow "{name}" not found (run setup or reset first)')


def configure(session, name: str, enable=(), disable=(), parameters: dict | None = None) -> None:
    """Enables/disables nodes and overrides node parameters, then saves the workflow (as a student would)."""
    wf = session.get_workflow(workflow_id(session, name))
    nodes = {node["name"]: node for node in wf["nodes"]}
    wanted = [*enable, *disable, *(parameters or {})]
    unknown = [n for n in wanted if n not in nodes]
    if unknown:
        raise RagError(f'{name}: no node named {", ".join(unknown)}')
    for n in enable:
        nodes[n]["disabled"] = False
    for n in disable:
        nodes[n]["disabled"] = True
    for n, params in (parameters or {}).items():
        nodes[n]["parameters"].update(params)
    session.update_workflow(wf["id"], wf)


def set_run_label(session, label: str) -> None:
    """Sets the label 04 Evaluate saves with its run (Set node "Run label"; keeps the assignment's id)."""
    wf = session.get_workflow(workflow_id(session, WF_EVALUATE))
    node = next((n for n in wf["nodes"] if n["name"] == "Run label"), None)
    if node is None:
        raise RagError(f'{WF_EVALUATE}: no node named Run label')
    assignment = next((a for a in node["parameters"]["assignments"]["assignments"] if a["name"] == "label"), None)
    if assignment is None:
        raise RagError(f'{WF_EVALUATE}: "Run label" has no field "label"')
    assignment["value"] = label
    session.update_workflow(wf["id"], wf)


def run(session, name: str, trigger: str = "Start", timeout: float = 1800, sleep=time.sleep) -> str:
    """Starts a manual run and waits for it; raises RagError with n8n's error message on failure."""
    execution_id = session.run_workflow(workflow_id(session, name), trigger)
    waited = 0.0
    while True:
        execution = session.get_execution(execution_id)
        if execution["status"] not in RUNNING:
            break
        if waited >= timeout:
            raise RagError(f"{name}: still running after {timeout:.0f}s (execution {execution_id})")
        sleep(2)
        waited += 2
    if execution["status"] != "success":
        result = parse(execution["data"]).get("resultData", {}) if execution.get("data") else {}
        error = (result.get("error") or {}).get("message", "no error message")
        raise RagError(f'{name} {execution["status"]}: {result.get("lastNodeExecuted", "?")}: {error}')
    return execution_id


def latest_run(session) -> dict:
    project = session.personal_project_id()
    table = next((t for t in session.list_data_tables(project) if t["name"] == TABLE_RUNS), None)
    if table is None:
        raise RagError(f'data table "{TABLE_RUNS}" missing')
    rows = [r for r in session.list_data_table_rows(project, table["id"]) if r.get("run_at")]
    if not rows:
        raise RagError("no evaluation run saved")
    run_ = max(rows, key=lambda r: str(r["run_at"]))
    return {**run_, "details": json.loads(run_["details"])}


def node_output(session, execution_id: str, node: str) -> dict:
    """The first output item (json) of a node in a finished execution, e.g. the Agent's {"output": ...}."""
    execution = session.get_execution(execution_id)
    result = parse(execution["data"]).get("resultData", {}) if execution.get("data") else {}
    try:
        return result["runData"][node][0]["data"]["main"][0][0]["json"]
    except (KeyError, IndexError, TypeError):
        raise RagError(f'execution {execution_id}: no output from node "{node}"') from None
