import json
import random

import pytest

from lab.accounts import AccountStore
from lab.config import Settings
from lab.n8n import N8nError
from lab.provision import CRED_LAB_AI, CRED_VECTOR_DB, ProvisionError, Provisioner
from tests.fakes import FakeLiteLLM, FakeN8nServer, FakeQdrant

TEMPLATE = json.dumps({
    "name": "00 Connection test",
    "nodes": [{"credentials": {"openAiApi": {"id": "__LAB_AI_CRED_ID__"}, "qdrantApi": {"id": "__VECTOR_DB_CRED_ID__"}},
               "parameters": {"c": "__COLLECTION__", "a": "__ACCOUNT__", "l": "__LITELLM_URL__",
                              "q": "__QDRANT_URL__", "e": "__EMBED_MODEL__"}}],
    "connections": {}, "settings": {},
})


LOG = []


@pytest.fixture
def env(tmp_path):
    settings = Settings.from_env({
        "LAB_HOST": "h", "LAB_OWNER_EMAIL": "owner@lab.local", "LAB_OWNER_PASSWORD": "Owner-1234",
        "LITELLM_MASTER_KEY": "sk-m", "QDRANT_API_KEY": "qk",
    })
    store = AccountStore.load(tmp_path / "accounts.json", "lab.local", random.Random(1))
    server, litellm, qdrant = FakeN8nServer(), FakeLiteLLM(), FakeQdrant()
    prov = Provisioner(settings, store, server.client, litellm, qdrant, [("00.json", TEMPLATE)], log=LOG.append)
    LOG.clear()
    return prov, server, litellm, qdrant, store


def creds_of(server, email):
    return {c["name"]: c for c in server.credentials[email].values()}


def test_setup_provisions_owner_users_keys_credentials_and_workflows(env):
    prov, server, litellm, _, store = env
    prov.setup()
    assert server.deleted == [] and prov.qdrant.deleted == []
    assert server.owner == ("owner@lab.local", "Owner-1234")
    assert len(server.users) == 10
    acc = store.get("student03")
    creds = creds_of(server, acc.email)
    assert creds[CRED_LAB_AI]["data"] == {"apiKey": acc.litellm_key, "url": "http://litellm:4000/v1"}
    assert creds[CRED_VECTOR_DB]["data"] == {"qdrantUrl": "http://qdrant:6333", "apiKey": "qk"}
    assert litellm.keys[acc.litellm_key] == "student03"
    (wf,) = server.workflows[acc.email].values()
    assert wf["nodes"][0]["parameters"] == {"c": "student03", "a": "student03", "l": "http://litellm:4000",
                                            "q": "http://qdrant:6333", "e": "embed-bge-m3"}
    lab_ai_id = next(i for i, c in server.credentials[acc.email].items() if c["name"] == CRED_LAB_AI)
    assert wf["nodes"][0]["credentials"]["openAiApi"]["id"] == lab_ai_id


def test_setup_is_idempotent_and_keeps_student_work(env):
    prov, server, litellm, _, store = env
    prov.setup()
    email = store.get("student01").email
    server.workflows[email]["mine"] = {"name": "My experiment"}
    prov.setup()
    assert len(server.users) == 10
    assert len(litellm.keys) == 10
    assert len(server.credentials[email]) == 2
    assert sorted(w["name"] for w in server.workflows[email].values()) == ["00 Connection test", "My experiment"]


def test_setup_recreates_user_whose_password_is_unknown(env):
    prov, server, _, _, store = env
    prov.setup()
    acc = store.get("student02")
    server.users[acc.email]["password"] = "something-else"
    acc.n8n_user_id = None  # state file lost
    prov.setup()
    assert server.users[acc.email]["password"] == acc.password


def cred_id(server, email, name=CRED_LAB_AI):
    return next(i for i, c in server.credentials[email].items() if c["name"] == name)


def test_lost_key_is_replaced_in_place_without_losing_student_work(env):
    prov, server, litellm, _, store = env
    prov.setup()
    acc = store.get("student04")
    old_key, old_id = acc.litellm_key, cred_id(server, acc.email)
    server.workflows[acc.email]["mine"] = {"name": "My experiment"}
    litellm.keys.pop(old_key)
    prov.setup()
    assert acc.litellm_key != old_key
    assert creds_of(server, acc.email)[CRED_LAB_AI]["data"]["apiKey"] == acc.litellm_key
    assert cred_id(server, acc.email) == old_id
    assert "My experiment" in [w["name"] for w in server.workflows[acc.email].values()]
    assert server.deleted == []


def test_setup_repairs_credential_even_when_stored_key_is_valid(env):
    prov, server, _, _, store = env
    prov.setup()
    acc = store.get("student01")
    server.credentials[acc.email][cred_id(server, acc.email)]["data"]["apiKey"] = "stale"
    prov.setup()
    assert creds_of(server, acc.email)[CRED_LAB_AI]["data"]["apiKey"] == acc.litellm_key


def test_revoke_keys_then_setup_gives_new_keys_and_deletes_nothing(env):
    prov, server, litellm, _, store = env
    prov.setup()
    prov.revoke_keys()
    prov.setup()
    acc = store.get("student02")
    assert acc.litellm_key in litellm.keys
    assert creds_of(server, acc.email)[CRED_LAB_AI]["data"]["apiKey"] == acc.litellm_key
    assert server.deleted == []


def test_login_429_on_existing_user_fails_only_that_account(env):
    prov, server, _, _, store = env
    prov.setup()
    bad = store.get("student03")
    server.fail_login[bad.email] = 429
    with pytest.raises(ProvisionError, match="student03") as exc:
        prov.setup()
    assert str(exc.value) == "setup failed for: student03"
    assert server.deleted == []
    assert bad.email in server.users
    assert server.logins[store.get("tutor02").email] == 2  # second run still processed the last account


def test_changed_password_is_skipped_not_deleted(env):
    prov, server, _, _, store = env
    prov.setup()
    acc = store.get("student05")
    server.users[acc.email]["password"] = "changed-by-student"
    with pytest.raises(ProvisionError, match="student05"):
        prov.setup()
    assert server.deleted == []
    assert any("password was changed in n8n - skipped (use ./reset.sh student05" in m for m in LOG)


def test_lost_state_recreates_user_and_logs_loudly(env):
    prov, server, _, _, store = env
    prov.setup()
    acc = store.get("student06")
    server.users[acc.email]["password"] = "something-else"
    acc.n8n_user_id = None
    prov.setup()
    assert server.users[acc.email]["password"] == acc.password
    assert any("state file lost" in m for m in LOG)


def test_lost_state_file_replaces_orphaned_litellm_key(env):
    prov, server, litellm, _, store = env
    prov.setup()
    acc = store.get("student06")
    orphan = acc.litellm_key
    acc.litellm_key = None  # state file lost: the key with alias student06 still exists in LiteLLM
    prov.setup()
    assert acc.litellm_key and acc.litellm_key != orphan
    assert orphan not in litellm.keys
    assert creds_of(server, acc.email)[CRED_LAB_AI]["data"]["apiKey"] == acc.litellm_key


def test_litellm_5xx_fails_that_account_only(env):
    prov, server, litellm, _, store = env
    prov.setup()
    real = litellm.key_is_valid
    bad_key = store.get("student07").litellm_key

    def flaky(key):
        if key == bad_key:
            litellm.info_error = 502
            try:
                return real(key)
            finally:
                litellm.info_error = None
        return real(key)

    litellm.key_is_valid = flaky
    with pytest.raises(ProvisionError, match="^setup failed for: student07$"):
        prov.setup()
    assert server.deleted == []
    assert store.get("student07").litellm_key == bad_key


def test_each_account_logs_in_once_per_setup_run(env):
    prov, server, *_ = env
    prov.setup()
    assert all(n == 1 for e, n in server.logins.items() if e != "owner@lab.local")
    server.logins.clear()
    prov.setup()
    assert all(n == 1 for e, n in server.logins.items() if e != "owner@lab.local")


def test_reset_wipes_and_reprovisions_only_named_accounts(env):
    prov, server, _, qdrant, store = env
    prov.setup()
    s1, s2 = store.get("student01").email, store.get("student02").email
    server.workflows[s1]["mine"] = {"name": "My experiment"}
    server.workflows[s2]["mine"] = {"name": "My experiment"}
    prov.reset(["student01"])
    assert [w["name"] for w in server.workflows[s1].values()] == ["00 Connection test"]
    assert len(server.workflows[s2]) == 2
    assert qdrant.deleted == ["student01"]


def test_reset_rejects_unknown_account(env):
    prov, *_ = env
    with pytest.raises(KeyError):
        prov.reset(["nobody"])


def test_revoke_keys_deletes_all_and_clears_state(env):
    prov, _, litellm, _, store = env
    prov.setup()
    prov.revoke_keys()
    assert litellm.keys == {}
    assert all(acc.litellm_key is None for acc in store.accounts())


def test_reset_deletes_archived_workflows_too(env):
    prov, server, _, _, store = env
    prov.setup()
    email = store.get("student01").email
    server.archived[email] = {"old": {"name": "Archived one"}}
    prov.reset(["student01"])
    assert server.archived[email] == {}


def test_reset_after_revoke_issues_fresh_key(env):
    prov, server, litellm, _, store = env
    prov.setup()
    prov.revoke_keys()
    prov.reset(["student01"])
    acc = store.get("student01")
    assert acc.litellm_key in litellm.keys
    assert creds_of(server, acc.email)[CRED_LAB_AI]["data"]["apiKey"] == acc.litellm_key


def test_reset_recovers_account_with_changed_password(env):
    prov, server, _, _, store = env
    prov.setup()
    acc = store.get("student05")
    server.users[acc.email]["password"] = "x"
    prov.reset(["student05"])
    server.client().login(acc.email, acc.password)  # raises if the stored password does not work
    assert [w["name"] for w in server.workflows[acc.email].values()] == ["00 Connection test"]
    assert any("login failed - user recreated" in m for m in LOG)


def test_reset_recreates_missing_user(env):
    prov, server, _, _, store = env
    prov.setup()
    acc = store.get("student06")
    del server.users[acc.email]
    prov.reset(["student06"])
    server.client().login(acc.email, acc.password)
    assert len(server.workflows[acc.email]) == 1


def test_reset_login_429_raises_and_deletes_nothing(env):
    prov, server, *_ = env
    prov.setup()
    email = "student01@lab.local"
    server.fail_login[email] = 429
    with pytest.raises(N8nError):
        prov.reset(["student01"])
    assert server.deleted == []


def test_setup_updates_vector_db_credential_every_run(env):
    prov, server, _, _, store = env
    prov.setup()
    acc = store.get("student01")
    vid = cred_id(server, acc.email, CRED_VECTOR_DB)
    server.credentials[acc.email][vid]["data"]["apiKey"] = "stale"
    prov.setup()
    assert cred_id(server, acc.email, CRED_VECTOR_DB) == vid
    assert creds_of(server, acc.email)[CRED_VECTOR_DB]["data"]["apiKey"] == "qk"
