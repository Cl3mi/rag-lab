import json
import random
import re

from lab.accounts import ACCOUNT_NAMES, CHECK_ACCOUNT, AccountStore, generate_password


def test_account_names_are_8_students_and_2_tutors():
    assert ACCOUNT_NAMES[:8] == [f"student{i:02d}" for i in range(1, 9)]
    assert ACCOUNT_NAMES[8:] == ["tutor01", "tutor02"]


def test_generated_password_meets_n8n_policy():
    rng = random.Random(1)
    for _ in range(50):
        pw = generate_password(rng)
        assert 8 <= len(pw) <= 64
        assert re.search(r"\d", pw) and re.search(r"[A-Z]", pw)


def test_store_creates_accounts_once_and_persists(tmp_path):
    path = tmp_path / "accounts.json"
    store = AccountStore.load(path, "lab.local", random.Random(1))
    first = store.get("student01")
    assert first.email == "student01@lab.local"
    assert first.collection == "student01"
    first.litellm_key = "sk-abc"
    store.save()

    again = AccountStore.load(path, "lab.local", random.Random(99))
    assert again.get("student01").password == first.password
    assert again.get("student01").litellm_key == "sk-abc"
    assert [a.name for a in again.accounts()] == ACCOUNT_NAMES
    assert json.loads(path.read_text())["student01"]["password"] == first.password


def test_display_name_splits_role_and_number():
    store = AccountStore({}, "lab.local", random.Random(1))
    assert store.get("tutor02").display_name == ("Tutor", "02")
    assert store.get("student07").display_name == ("Student", "07")


def test_save_is_atomic_and_owner_only(tmp_path):
    import os
    path = tmp_path / "accounts.json"
    AccountStore.load(path, "lab.local", random.Random(1))
    assert os.stat(path).st_mode & 0o777 == 0o600
    assert [p.name for p in tmp_path.iterdir()] == ["accounts.json"]


def test_provisioned_adds_the_hidden_check_account():
    store = AccountStore({}, "lab.local", random.Random(1))
    assert [a.name for a in store.provisioned()] == ACCOUNT_NAMES + [CHECK_ACCOUNT]
    assert len(store.accounts()) == 10
    assert store.get("ragcheck").email == "ragcheck@lab.local"
    assert store.get("ragcheck").display_name == ("Rag", "Check")


def test_vector_role_schema_and_table_names():
    acc = AccountStore({}, "lab.local", random.Random(1)).get("student01")
    assert (acc.pg_role, acc.schema, acc.table) == ("vec_student01", "student01", "chunks")
    assert acc.pg_password is None


def test_pg_password_round_trips_and_old_files_still_load(tmp_path):
    path = tmp_path / "accounts.json"
    store = AccountStore.load(path, "lab.local", random.Random(1))
    store.get("student02").pg_password = "secret"
    store.save()
    assert AccountStore.load(path, "lab.local", random.Random(2)).get("student02").pg_password == "secret"

    data = json.loads(path.read_text())
    for entry in data.values():
        entry.pop("pg_password")
    path.write_text(json.dumps(data))
    assert AccountStore.load(path, "lab.local", random.Random(3)).get("student02").pg_password is None
