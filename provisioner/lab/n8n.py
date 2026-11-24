"""Client for n8n's internal REST API (/rest), verified against n8n 2.48.8.

One client = one browser session (cookie jar). Create one per user you log in as.
"""
from urllib.parse import parse_qs, urlparse

import httpx


class N8nError(RuntimeError):
    pass


class N8nClient:
    def __init__(self, base_url: str, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(base_url=base_url, transport=transport, timeout=60)

    def _call(self, method: str, path: str, **kwargs):
        response = self._http.request(method, path, **kwargs)
        if response.status_code >= 400:
            raise N8nError(f"{method} {path} -> {response.status_code}: {response.text[:300]}")
        return response.json().get("data")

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

    def login(self, email: str, password: str) -> None:
        self._call("POST", "/rest/login", json={"emailOrLdapLoginId": email, "password": password})

    def list_users(self) -> list[dict]:
        data = self._call("GET", "/rest/users")
        return data["items"] if isinstance(data, dict) else data

    def invite(self, email: str) -> str:
        data = self._call("POST", "/rest/invitations", json=[{"email": email, "role": "global:member"}])
        result = data[0]
        if result.get("error"):
            raise N8nError(f"Invitation for {email} failed: {result['error']}")
        query = urlparse(result["user"]["inviteAcceptUrl"]).query
        return parse_qs(query)["token"][0]

    def accept_invitation(self, token: str, first_name: str, last_name: str, password: str) -> str:
        body = {"token": token, "firstName": first_name, "lastName": last_name, "password": password}
        return self._call("POST", "/rest/invitations/accept", json=body)["id"]

    def delete_user(self, user_id: str) -> None:
        self._call("DELETE", f"/rest/users/{user_id}")

    def list_credentials(self) -> list[dict]:
        return self._call("GET", "/rest/credentials")

    def create_credential(self, name: str, type_: str, data: dict) -> str:
        return self._call("POST", "/rest/credentials", json={"name": name, "type": type_, "data": data})["id"]

    def delete_credential(self, credential_id: str) -> None:
        self._call("DELETE", f"/rest/credentials/{credential_id}")

    def list_workflows(self) -> list[dict]:
        return self._call("GET", "/rest/workflows")

    def create_workflow(self, workflow: dict) -> str:
        return self._call("POST", "/rest/workflows", json=workflow)["id"]

    def delete_workflow(self, workflow_id: str) -> None:
        self._call("POST", f"/rest/workflows/{workflow_id}/archive")
        self._call("DELETE", f"/rest/workflows/{workflow_id}")
