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


def test_secure_cookie_is_sent_over_internal_http():
    # n8n marks its auth cookie Secure when N8N_SECURE_COOKIE=true (the public tunnel).
    # The provisioner reaches n8n over the trusted internal network (http://n8n:5678), so its
    # cookie jar must send that Secure cookie over http - otherwise every call after login 401s.
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.path == "/rest/login":
            cookie = "n8n-auth=sess; Path=/; HttpOnly; Secure; SameSite=Lax"
            return httpx.Response(200, json={"data": {}}, headers={"set-cookie": cookie})
        return httpx.Response(200, json={"data": []})

    client = make_client(handler)
    client.login("a@b", "pw")
    client.list_users()
    assert "n8n-auth=sess" in seen[1].headers.get("cookie", "")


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


def test_accept_invitation_does_not_overwrite_owner_session():
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.path == "/rest/login":
            return httpx.Response(200, json={"data": {}}, headers={"set-cookie": "n8n-auth=owner; Path=/"})
        if request.url.path == "/rest/invitations/accept":
            return httpx.Response(200, json={"data": {"id": "u9"}}, headers={"set-cookie": "n8n-auth=invitee; Path=/"})
        return httpx.Response(200, json={"data": []})

    client = make_client(handler)
    client.login("o@b", "pw")
    assert client.accept_invitation("tok", "A", "B", "pw") == "u9"
    client.list_users()
    assert "n8n-auth=owner" in seen[-1].headers["cookie"]
    assert "invitee" not in seen[-1].headers["cookie"]


def test_list_users_requests_take_100_and_fails_on_truncation():
    def handler(request):
        assert request.url.params["take"] == "100"
        return httpx.Response(200, json={"data": {"items": [{"id": "1"}], "count": 2}})

    with pytest.raises(N8nError, match="truncated"):
        make_client(handler).list_users()


def test_invite_without_token_raises_n8n_error():
    def handler(request):
        return httpx.Response(200, json={"data": [{"user": {"id": "u1"}, "error": ""}]})

    with pytest.raises(N8nError, match="token"):
        make_client(handler).invite("s@lab.local")


def test_non_json_success_raises_n8n_error_and_empty_body_is_none():
    bodies = iter([httpx.Response(200, text="<html>"), httpx.Response(200, content=b"")])

    def handler(request):
        return next(bodies)

    client = make_client(handler)
    with pytest.raises(N8nError, match="JSON"):
        client.list_credentials()
    assert client.list_credentials() is None


def test_login_retries_on_429_using_retry_after():
    answers = iter([httpx.Response(429, headers={"retry-after": "7"}), httpx.Response(200, json={"data": {}})])
    sleeps = []
    client = N8nClient("http://n8n", transport=httpx.MockTransport(lambda r: next(answers)), sleep=sleeps.append)
    client.login("a@b", "pw")
    assert sleeps == [7]


def test_login_gives_up_after_two_retries_and_default_wait():
    sleeps = []
    client = N8nClient("http://n8n", transport=httpx.MockTransport(lambda r: httpx.Response(429)), sleep=sleeps.append)
    with pytest.raises(N8nError) as exc:
        client.login("a@b", "pw")
    assert exc.value.status_code == 429
    assert sleeps == [61, 61]


def test_invite_waits_out_429_with_retry_after():
    # n8n 2.48.8: POST /rest/invitations allows 10 requests per 5 minutes per IP.
    url = "http://localhost:5678/signup?token=tok"
    answers = iter([httpx.Response(429, headers={"retry-after": "120"}),
                    httpx.Response(200, json={"data": [{"user": {"id": "u1", "inviteAcceptUrl": url}, "error": ""}]})])
    sleeps = []
    client = N8nClient("http://n8n", transport=httpx.MockTransport(lambda r: next(answers)), sleep=sleeps.append)
    assert client.invite("s@lab.local") == "tok"
    assert sleeps == [120]


def test_invite_default_wait_covers_the_five_minute_window():
    sleeps = []
    client = N8nClient("http://n8n", transport=httpx.MockTransport(lambda r: httpx.Response(429)), sleep=sleeps.append)
    with pytest.raises(N8nError) as exc:
        client.invite("s@lab.local")
    assert exc.value.status_code == 429
    assert sleeps == [301, 301]


def test_login_wrong_password_has_status_401():
    client = make_client(lambda r: httpx.Response(401, text="nope"))
    with pytest.raises(N8nError) as exc:
        client.login("a@b", "pw")
    assert exc.value.status_code == 401


def test_update_credential_patches_in_place():
    def handler(request):
        assert request.method == "PATCH" and request.url.path == "/rest/credentials/c1"
        assert json.loads(request.content) == {"name": "Lab AI", "type": "openAiApi", "data": {"apiKey": "k"}}
        return httpx.Response(200, json={"data": {"id": "c1"}})

    make_client(handler).update_credential("c1", "Lab AI", "openAiApi", {"apiKey": "k"})


def test_list_workflows_archived_sends_filter():
    def handler(request):
        assert json.loads(request.url.params["filter"]) == {"isArchived": True}
        return httpx.Response(200, json={"data": []})

    make_client(handler).list_workflows(archived=True)


def test_delete_archived_workflow_skips_archive_call():
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        return httpx.Response(200, json={"data": True})

    make_client(handler).delete_workflow("w1", archived=True)
    assert calls == [("DELETE", "/rest/workflows/w1")]


def test_data_table_calls():
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path, json.loads(request.content) if request.content else None))
        if request.url.path == "/rest/projects/personal":
            return httpx.Response(200, json={"data": {"id": "P1"}})
        if request.method == "GET" and request.url.path.endswith("/rows"):
            return httpx.Response(200, json={"data": {"count": 1, "data": [{"label": "naive"}]}})
        if request.method == "GET":
            return httpx.Response(200, json={"data": {"count": 1, "data": [{"id": "T1", "name": "Evaluation runs"}]}})
        if request.method == "POST":
            return httpx.Response(200, json={"data": {"id": "T2"}})
        return httpx.Response(200, json={"data": True})

    c = make_client(handler)
    assert c.personal_project_id() == "P1"
    assert c.list_data_tables("P1") == [{"id": "T1", "name": "Evaluation runs"}]
    assert c.create_data_table("P1", "Evaluation runs", [{"name": "label", "type": "string"}]) == "T2"
    assert c.list_data_table_rows("P1", "T1") == [{"label": "naive"}]
    c.delete_data_table("P1", "T1")
    assert calls[2] == ("POST", "/rest/projects/P1/data-tables",
                        {"name": "Evaluation runs", "columns": [{"name": "label", "type": "string"}]})
    assert calls[-1][:2] == ("DELETE", "/rest/projects/P1/data-tables/T1")


def test_workflow_update_activate_run_and_execution():
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path, json.loads(request.content) if request.content else None))
        if request.url.path.endswith("/run"):
            return httpx.Response(200, json={"data": {"executionId": "42"}})
        if request.url.path.startswith("/rest/executions/"):
            return httpx.Response(200, json={"data": {"status": "success", "data": "[]"}})
        return httpx.Response(200, json={"data": {"id": "W1", "versionId": "v2", "active": True}})

    c = make_client(handler)
    assert c.get_workflow("W1")["versionId"] == "v2"
    c.update_workflow("W1", {"nodes": [1], "connections": {}, "versionId": "v1", "name": "x"})
    c.activate_workflow("W1", "v2")
    assert c.run_workflow("W1", "Start") == "42"
    assert c.get_execution("42")["status"] == "success"
    assert calls[1] == ("PATCH", "/rest/workflows/W1", {"nodes": [1], "connections": {}, "versionId": "v1"})
    assert calls[2] == ("POST", "/rest/workflows/W1/activate", {"versionId": "v2"})
    assert calls[3] == ("POST", "/rest/workflows/W1/run", {"triggerToStartFrom": {"name": "Start"}})


def test_delete_workflow_retries_409_after_archiving():
    calls, sleeps = [], []

    def handler(request):
        calls.append((request.method, request.url.path))
        if request.method == "DELETE" and calls.count(("DELETE", request.url.path)) <= 2:
            return httpx.Response(409, json={"message": "still active"})
        return httpx.Response(200, json={"data": True})

    client = N8nClient("http://n8n", transport=httpx.MockTransport(handler), sleep=sleeps.append)
    client.delete_workflow("W1")
    assert [m for m, _ in calls] == ["POST", "DELETE", "DELETE", "DELETE"]
    assert sleeps == [1, 1]


def test_delete_workflow_gives_up_after_10_conflicts():
    deletes, sleeps = [], []

    def handler(request):
        if request.method == "DELETE":
            deletes.append(1)
            return httpx.Response(409, json={"message": "still active"})
        return httpx.Response(200, json={"data": True})

    client = N8nClient("http://n8n", transport=httpx.MockTransport(handler), sleep=sleeps.append)
    with pytest.raises(N8nError) as exc:
        client.delete_workflow("W1")
    assert exc.value.status_code == 409
    assert len(deletes) == 10 and len(sleeps) == 9


def test_list_data_table_rows_pages_sorted_newest_first_until_count():
    queries = []

    def handler(request):
        queries.append(dict(request.url.params))
        skip = int(request.url.params["skip"])
        rows = [{"id": i} for i in range(skip, min(skip + 250, 300))]
        return httpx.Response(200, json={"data": {"count": 300, "data": rows}})

    rows = make_client(handler).list_data_table_rows("P", "T")
    assert len(rows) == 300
    assert queries == [{"take": "250", "skip": "0", "sortBy": "run_at:desc"},
                       {"take": "250", "skip": "250", "sortBy": "run_at:desc"}]


def test_list_data_table_rows_stops_on_empty_page():
    def handler(request):
        return httpx.Response(200, json={"data": {"count": 5, "data": []}})

    assert make_client(handler).list_data_table_rows("P", "T") == []
