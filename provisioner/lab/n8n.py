"""Client for n8n's internal REST API (/rest), verified against n8n 2.48.8.

One client = one browser session (cookie jar). Create one per user you log in as.
"""
import time
from urllib.parse import parse_qs, urlparse

import httpx


class N8nError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None, retry_after: int | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


def _token_from(url: str | None) -> str:
    tokens = parse_qs(urlparse(url or "").query).get("token")
    if not tokens:
        raise N8nError(f"Invitation response has no token in inviteAcceptUrl: {url!r}")
    return tokens[0]


class N8nClient:
    def __init__(self, base_url: str, transport: httpx.BaseTransport | None = None, sleep=time.sleep):
        self._sleep = sleep
        self._base_url = base_url
        self._transport = transport
        self._http = httpx.Client(base_url=base_url, transport=transport, timeout=60)

    def _call(self, method: str, path: str, **kwargs):
        response = self._http.request(method, path, **kwargs)
        # n8n marks its auth cookie Secure when N8N_SECURE_COOKIE=true (needed for the public
        # Cloudflare tunnel), but the provisioner reaches n8n over the trusted internal network
        # (http://n8n:5678). httpx withholds a Secure cookie over http, so the call after
        # /rest/login would 401; clear the flag to send it on the trusted internal link.
        for cookie in self._http.cookies.jar:
            cookie.secure = False
        if response.status_code >= 400:
            header = response.headers.get("retry-after", "")
            retry_after = int(header) if header.isdigit() else None
            raise N8nError(f"{method} {path} -> {response.status_code}: {response.text[:300]}",
                           response.status_code, retry_after)
        return self._data(method, path, response)

    @staticmethod
    def _data(method: str, path: str, response: httpx.Response):
        if not response.content:
            return None
        try:
            return response.json().get("data")
        except ValueError as exc:
            raise N8nError(f"{method} {path} returned non-JSON body: {response.text[:200]}") from exc

    def is_ready(self) -> bool:
        try:
            return self._http.get("/healthz/readiness").status_code == 200
        except httpx.HTTPError:
            return False

    def needs_owner_setup(self) -> bool:
        settings = self._call("GET", "/rest/settings")
        return bool(settings["userManagement"]["showSetupOnFirstLoad"])

    def setup_owner(self, email: str, password: str) -> None:
        body = {"email": email, "firstName": "Lab", "lastName": "Instructor", "password": password}
        self._call("POST", "/rest/owner/setup", json=body)

    def _call_waiting_out_429(self, default_wait: int, method: str, path: str, **kwargs):
        """n8n rate-limits some routes; wait for the Retry-After it sends instead of failing (3 tries)."""
        for attempt in range(3):
            try:
                return self._call(method, path, **kwargs)
            except N8nError as exc:
                if exc.status_code != 429 or attempt == 2:
                    raise
                wait = exc.retry_after or default_wait
                if wait > 10:
                    print(f"   n8n rate limit on {path} - waiting {wait}s", flush=True)
                self._sleep(wait)

    def login(self, email: str, password: str) -> None:
        # n8n allows 5 logins per minute per email.
        self._call_waiting_out_429(61, "POST", "/rest/login",
                                   json={"emailOrLdapLoginId": email, "password": password})

    def list_users(self) -> list[dict]:
        data = self._call("GET", "/rest/users", params={"take": 100})
        if not isinstance(data, dict):
            return data
        if data.get("count", len(data["items"])) > len(data["items"]):
            raise N8nError(f"User list truncated: {len(data['items'])} of {data['count']}")
        return data["items"]

    def invite(self, email: str) -> str:
        # n8n allows 10 invitation requests per 5 minutes per IP, so the 11th within 5 minutes has to wait.
        data = self._call_waiting_out_429(301, "POST", "/rest/invitations",
                                          json=[{"email": email, "role": "global:member"}])
        result = data[0]
        if result.get("error"):
            raise N8nError(f"Invitation for {email} failed: {result['error']}")
        return _token_from(result.get("user", {}).get("inviteAcceptUrl"))

    def accept_invitation(self, token: str, first_name: str, last_name: str, password: str) -> str:
        body = {"token": token, "firstName": first_name, "lastName": last_name, "password": password}
        # n8n answers with the invitee's session cookie; a separate client keeps the caller's session intact.
        path = "/rest/invitations/accept"
        with httpx.Client(base_url=self._base_url, transport=self._transport, timeout=60) as http:
            response = http.post(path, json=body)
        if response.status_code >= 400:
            raise N8nError(f"POST {path} -> {response.status_code}: {response.text[:300]}", response.status_code)
        return self._data("POST", path, response)["id"]

    def delete_user(self, user_id: str) -> None:
        self._call("DELETE", f"/rest/users/{user_id}")

    def list_credentials(self) -> list[dict]:
        return self._call("GET", "/rest/credentials")

    def create_credential(self, name: str, type_: str, data: dict) -> str:
        return self._call("POST", "/rest/credentials", json={"name": name, "type": type_, "data": data})["id"]

    def update_credential(self, credential_id: str, name: str, type_: str, data: dict) -> None:
        self._call("PATCH", f"/rest/credentials/{credential_id}", json={"name": name, "type": type_, "data": data})

    def delete_credential(self, credential_id: str) -> None:
        self._call("DELETE", f"/rest/credentials/{credential_id}")

    def list_workflows(self, archived: bool = False) -> list[dict]:
        params = {"filter": '{"isArchived":true}'} if archived else None
        return self._call("GET", "/rest/workflows", params=params)

    def create_workflow(self, workflow: dict) -> str:
        return self._call("POST", "/rest/workflows", json=workflow)["id"]

    def delete_workflow(self, workflow_id: str, archived: bool = False) -> None:
        if not archived:
            self._call("POST", f"/rest/workflows/{workflow_id}/archive")
        # Archiving a published workflow succeeds, but n8n deactivates it asynchronously (~1 s);
        # a DELETE in that window answers 409.
        for attempt in range(10):
            try:
                self._call("DELETE", f"/rest/workflows/{workflow_id}")
                return
            except N8nError as exc:
                if exc.status_code != 409 or attempt == 9:
                    raise
                self._sleep(1)

    def get_workflow(self, workflow_id: str) -> dict:
        return self._call("GET", f"/rest/workflows/{workflow_id}")

    def update_workflow(self, workflow_id: str, workflow: dict) -> None:
        """Saves nodes and connections (a new draft); versionId guards against overwriting a newer save."""
        body = {key: workflow[key] for key in ("nodes", "connections", "versionId")}
        self._call("PATCH", f"/rest/workflows/{workflow_id}", json=body)

    def activate_workflow(self, workflow_id: str, version_id: str) -> None:
        """Publishes the given version (n8n 2.x: 'publish'); webhooks go live about 1 s later."""
        self._call("POST", f"/rest/workflows/{workflow_id}/activate", json={"versionId": version_id})

    def run_workflow(self, workflow_id: str, trigger: str) -> str:
        """Starts a manual run from the named trigger node, like the editor's Execute button."""
        body = {"triggerToStartFrom": {"name": trigger}}
        return self._call("POST", f"/rest/workflows/{workflow_id}/run", json=body)["executionId"]

    def get_execution(self, execution_id: str) -> dict:
        return self._call("GET", f"/rest/executions/{execution_id}")

    # ---- data tables (per personal project)

    def personal_project_id(self) -> str:
        return self._call("GET", "/rest/projects/personal")["id"]

    def list_data_tables(self, project_id: str) -> list[dict]:
        return self._call("GET", f"/rest/projects/{project_id}/data-tables")["data"]

    def create_data_table(self, project_id: str, name: str, columns: list[dict]) -> str:
        body = {"name": name, "columns": columns}
        return self._call("POST", f"/rest/projects/{project_id}/data-tables", json=body)["id"]

    def delete_data_table(self, project_id: str, table_id: str) -> None:
        self._call("DELETE", f"/rest/projects/{project_id}/data-tables/{table_id}")

    def list_data_table_rows(self, project_id: str, table_id: str) -> list[dict]:
        """All rows, newest `run_at` first.

        The rows endpoint takes take (default 10, max 250), skip and sortBy=<column>:<asc|desc>;
        it answers {"count": total, "data": [...]}. We sort by run_at desc and page with take/skip
        until `count` rows are read (NULL ordering is database-specific, so we do not stop at one page).
        """
        path = f"/rest/projects/{project_id}/data-tables/{table_id}/rows"
        rows: list[dict] = []
        while True:
            page = self._call("GET", path, params={"take": 250, "skip": len(rows), "sortBy": "run_at:desc"})
            rows.extend(page["data"])
            if not page["data"] or len(rows) >= page["count"]:
                return rows
