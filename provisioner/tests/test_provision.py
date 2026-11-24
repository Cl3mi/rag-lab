import json
import random

import pytest

from lab.accounts import AccountStore
from lab.config import Settings
from lab.provision import CRED_LAB_AI, CRED_VECTOR_DB, Provisioner
from tests.fakes import FakeLiteLLM, FakeN8nServer, FakeQdrant

TEMPLATE = json.dumps({
    "name": "00 Connection test",
    "nodes": [{"credentials": {"openAiApi": {"id": "__LAB_AI_CRED_ID__"}, "qdrantApi": {"id": "__VECTOR_DB_CRED_ID__"}},
               "parameters": {"c": "__COLLECTION__", "a": "__ACCOUNT__"}}],
    "connections": {}, "settings": {},
})


@pytest.fixture
def env(tmp_path):
    settings = Settings.from_env({
        "LAB_HOST": "h", "LAB_OWNER_EMAIL": "owner@lab.local", "LAB_OWNER_PASSWORD": "Owner-1234",
        "LITELLM_MASTER_KEY": "sk-m", "QDRANT_API_KEY": "qk",
    })
    store = AccountStore.load(tmp_path / "accounts.json", "lab.local", random.Random(1))
    server, litellm, qdrant = FakeN8nServer(), FakeLiteLLM(), FakeQdrant()
    prov = Provisioner(settings, store, server.client, litellm, qdrant, [("00.json", TEMPLATE)], log=lambda m: None)
    return prov, server, litellm, qdrant, store


def creds_of(server, email):
    return {c["name"]: c for c in server.credentials[email].values()}


def test_setup_provisions_owner_users_keys_credentials_and_workflows(env):
    prov, server, litellm, _, store = env
    prov.setup()
    assert server.owner == ("owner@lab.local", "Owner-1234")
    assert len(server.users) == 10
    acc = store.get("student03")
    creds = creds_of(server, acc.email)
    assert creds[CRED_LAB_AI]["data"] == {"apiKey": acc.litellm_key, "url": "http://litellm:4000/v1"}
    assert creds[CRED_VECTOR_DB]["data"] == {"qdrantUrl": "http://qdrant:6333", "apiKey": "qk"}
    assert litellm.keys[acc.litellm_key] == "student03"
    (wf,) = server.workflows[acc.email].values()
    assert wf["nodes"][0]["parameters"] == {"c": "student03", "a": "student03"}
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
    prov.setup()
    assert server.users[acc.email]["password"] == acc.password


def test_setup_wipes_account_when_key_was_regenerated(env):
    prov, server, litellm, _, store = env
    prov.setup()
    acc = store.get("student04")
    old_key = acc.litellm_key
    server.workflows[acc.email]["mine"] = {"name": "My experiment"}
    litellm.keys.pop(old_key)
    prov.setup()
    assert acc.litellm_key != old_key
    assert creds_of(server, acc.email)[CRED_LAB_AI]["data"]["apiKey"] == acc.litellm_key
    assert [w["name"] for w in server.workflows[acc.email].values()] == ["00 Connection test"]


def test_reset_wipes_and_reprovisions_only_named_accounts(env):
    prov, server, _, qdrant, store = env
    prov.setup()
    qdrant.deleted.clear()  # setup wipes every account once, when it first issues its key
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
