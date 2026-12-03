import psycopg
import pytest

from lab.vectordb import VectorDB, VectorDBError


class FakeConn:
    def __init__(self, log, answers):
        self.log, self.answers = log, answers

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, query, params=None):
        text = query.as_string() if hasattr(query, "as_string") else query
        self.log.append((text, params))
        rows = next((rows for key, rows in self.answers.items() if key in text), [])
        if isinstance(rows, Exception):
            raise rows
        return type("Cur", (), {"fetchall": lambda self: rows})()


def client(answers=None):
    log = []
    connect = lambda dsn, autocommit: FakeConn(log, answers or {})
    return VectorDB("postgresql://x", connect=connect), log


def test_ensure_extension_is_idempotent_sql():
    db, log = client()
    db.ensure_extension()
    assert log == [("CREATE EXTENSION IF NOT EXISTS vector", None)]


def test_is_ready_needs_the_extension():
    assert client({"pg_extension": [(1,)]})[0].is_ready() is True
    assert client({"pg_extension": []})[0].is_ready() is False
    assert client({"pg_extension": psycopg.OperationalError("down")})[0].is_ready() is False


def test_delete_collection_drops_the_quoted_table():
    db, log = client()
    db.delete_collection("vec_student01")
    assert log == [('DROP TABLE IF EXISTS "vec_student01"', None)]


def test_delete_collection_raises_vectordb_error():
    db, _ = client({"DROP TABLE": psycopg.OperationalError("boom")})
    with pytest.raises(VectorDBError):
        db.delete_collection("vec_x")


def test_sources_returns_distinct_sources_and_skips_empty():
    db, _ = client({"to_regclass": [("vec_ragcheck",)], "DISTINCT": [("a.pdf",), ("b.pdf",), (None,)]})
    assert db.sources("vec_ragcheck") == {"a.pdf", "b.pdf"}


def test_sources_of_a_missing_table_is_empty():
    db, log = client({"to_regclass": [(None,)]})
    assert db.sources("vec_ragcheck") == set()
    assert not any("DISTINCT" in sql for sql, _ in log)
