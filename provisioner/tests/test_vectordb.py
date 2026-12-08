import psycopg
import pytest

from lab.vectordb import VectorDB, VectorDBError

VEC = "postgresql://x/vectors"
ADMIN = "postgresql://x/n8n"


class FakeConn:
    def __init__(self, log, answers, dsn):
        self.log, self.answers, self.dsn = log, answers, dsn

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, query, params=None):
        text = query.as_string() if hasattr(query, "as_string") else query
        self.log.append((self.dsn, text, params))
        rows = next((rows for key, rows in self.answers.items() if key in text), [])
        if isinstance(rows, Exception):
            raise rows
        return type("Cur", (), {"fetchall": lambda self: rows})()


def client(answers=None, **kwargs):
    log = []
    connect = lambda dsn, autocommit: FakeConn(log, answers or {}, dsn)
    return VectorDB(VEC, ADMIN, connect=connect, **kwargs), log


def texts(log, dsn=None):
    return [text for d, text, _ in log if dsn is None or d == dsn]


def test_ensure_database_creates_it_when_missing_and_locks_down_connect():
    db, log = client()
    db.ensure_database()
    admin = texts(log, ADMIN)
    assert 'CREATE DATABASE "vectors"' in admin
    assert 'REVOKE CONNECT ON DATABASE "n8n" FROM PUBLIC' not in admin  # absent protected DBs are skipped
    assert 'REVOKE CONNECT ON DATABASE "vectors" FROM PUBLIC' in admin
    assert texts(log, VEC) == ["REVOKE CREATE ON SCHEMA public FROM PUBLIC"]


def test_ensure_database_skips_create_when_present_and_revokes_on_existing_protected():
    db, log = client({"pg_database": [(1,)]})
    db.ensure_database()
    admin = texts(log, ADMIN)
    assert 'CREATE DATABASE "vectors"' not in admin
    for name in ("vectors", "n8n", "litellm", "postgres"):
        assert f'REVOKE CONNECT ON DATABASE "{name}" FROM PUBLIC' in admin
    assert texts(log, VEC) == ["REVOKE CREATE ON SCHEMA public FROM PUBLIC"]


def test_ensure_database_uses_constructor_names():
    db, log = client({"pg_database": [(1,)]}, protect=("only",))
    db.ensure_database()
    admin = texts(log, ADMIN)
    assert 'REVOKE CONNECT ON DATABASE "only" FROM PUBLIC' in admin
    assert 'REVOKE CONNECT ON DATABASE "n8n" FROM PUBLIC' not in admin


def test_ensure_extension_runs_on_the_vectors_dsn():
    db, log = client()
    db.ensure_extension()
    assert log == [(VEC, "CREATE EXTENSION IF NOT EXISTS vector", None)]


def test_ensure_account_creates_missing_role_with_password_literal():
    db, log = client({"pg_roles": []})
    db.ensure_account("student01", "vec_student01", "pw'1")
    admin = texts(log, ADMIN)
    assert ("CREATE ROLE \"vec_student01\" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD 'pw''1'") in admin
    assert 'GRANT CONNECT ON DATABASE "vectors" TO "vec_student01"' in admin
    assert 'ALTER ROLE "vec_student01" SET search_path = "student01", public' in admin
    assert texts(log, VEC) == ['CREATE SCHEMA IF NOT EXISTS "student01" AUTHORIZATION "vec_student01"']


def test_ensure_account_updates_password_of_existing_role():
    db, log = client({"pg_roles": [(1,)]})
    db.ensure_account("student01", "vec_student01", "new")
    admin = texts(log, ADMIN)
    assert 'ALTER ROLE "vec_student01" PASSWORD \'new\'' in admin
    assert not any(t.startswith("CREATE ROLE") for t in admin)


def test_role_statements_use_no_bound_parameters():
    db, log = client({"pg_roles": []})
    db.ensure_account("s", "vec_s", "pw")
    for _, text, params in log:
        if "ROLE" in text:
            assert params is None


def test_is_ready_needs_the_extension():
    assert client({"pg_extension": [(1,)]})[0].is_ready() is True
    assert client({"pg_extension": []})[0].is_ready() is False
    assert client({"pg_extension": psycopg.OperationalError("down")})[0].is_ready() is False
    db, log = client({"pg_extension": [(1,)]})
    db.is_ready()
    assert log[0][0] == VEC


def test_delete_collection_drops_the_quoted_schema():
    db, log = client()
    db.delete_collection("student01")
    assert log == [(VEC, 'DROP SCHEMA IF EXISTS "student01" CASCADE', None)]


def test_delete_collection_raises_vectordb_error():
    db, _ = client({"DROP SCHEMA": psycopg.OperationalError("boom")})
    with pytest.raises(VectorDBError):
        db.delete_collection("x")


def test_sources_returns_distinct_sources_and_skips_empty():
    db, log = client({"to_regclass": [("student01.chunks",)], "DISTINCT": [("a.pdf",), ("b.pdf",), (None,)]})
    assert db.sources("student01") == {"a.pdf", "b.pdf"}
    assert log[0][2] == ('"student01".chunks',)
    assert 'FROM "student01"."chunks"' in log[1][1]
    assert all(d == VEC for d, _, _ in log)


def test_sources_of_a_missing_table_is_empty():
    db, log = client({"to_regclass": [(None,)]})
    assert db.sources("student01") == set()
    assert not any("DISTINCT" in t for t in texts(log))
