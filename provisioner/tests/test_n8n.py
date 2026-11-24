import json

import httpx
import pytest

from lab.n8n import N8nClient, N8nError


def make_client(handler):
    return N8nClient("http://n8n", transport=httpx.MockTransport(handler))


def test_needs_owner_setup_reads_settings():
    def handler(request):
        assert request.url.path == "/rest/settings"
        return httpx.Response(200, json={"data": {"userManagement": {"showSetupOnFirstLoad": True}}})

    assert make_client(handler).needs_owner_setup() is True


def test_login_sends_email_field_and_keeps_cookie():
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.path == "/rest/login":
            assert json.loads(request.content) == {"emailOrLdapLoginId": "a@b", "password": "pw"}
            return httpx.Response(200, json={"data": {}}, headers={"set-cookie": "n8n-auth=xyz; Path=/"})
        return httpx.Response(200, json={"data": []})

    client = make_client(handler)
    client.login("a@b", "pw")
    client.list_credentials()
    assert "n8n-auth=xyz" in seen[1].headers["cookie"]


def test_invite_returns_token_from_accept_url():
    def handler(request):
        assert json.loads(request.content) == [{"email": "s@lab.local", "role": "global:member"}]
        url = "http://localhost:5678/signup?token=abc.def.ghi"
        return httpx.Response(200, json={"data": [{"user": {"id": "u1", "inviteAcceptUrl": url}, "error": ""}]})

    assert make_client(handler).invite("s@lab.local") == "abc.def.ghi"


def test_invite_error_is_raised():
    def handler(request):
        return httpx.Response(200, json={"data": [{"user": {"email": "s"}, "error": "already exists"}]})

    with pytest.raises(N8nError, match="already exists"):
        make_client(handler).invite("s")


def test_list_users_accepts_list_and_items_shapes():
    shapes = iter([{"data": [{"id": "1"}]}, {"data": {"items": [{"id": "2"}], "count": 1}}])

    def handler(request):
        return httpx.Response(200, json=next(shapes))

    client = make_client(handler)
    assert client.list_users() == [{"id": "1"}]
    assert client.list_users() == [{"id": "2"}]


def test_delete_workflow_archives_first():
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        return httpx.Response(200, json={"data": True})

    make_client(handler).delete_workflow("w1")
    assert calls == [("POST", "/rest/workflows/w1/archive"), ("DELETE", "/rest/workflows/w1")]


def test_http_error_raises_with_status_and_path():
    def handler(request):
        return httpx.Response(401, json={"message": "Wrong username or password."})

    with pytest.raises(N8nError, match=r"POST /rest/login -> 401"):
        make_client(handler).login("a", "b")
