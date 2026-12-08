"""Isolation checks against a real throwaway Postgres (pgvector). Skipped unless LAB_TEST_PG_ADMIN_DSN is set,
e.g. postgresql://postgres:x@127.0.0.1:55433/postgres (a superuser)."""
import os

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from lab.vectordb import VectorDB

ADMIN_DSN = os.environ.get("LAB_TEST_PG_ADMIN_DSN")
pytestmark = pytest.mark.skipif(not ADMIN_DSN, reason="LAB_TEST_PG_ADMIN_DSN not set")

DB = "vectors_it"


def dsn_for(database, user=None, password=None):
    kwargs = {"dbname": database}
    if user:
        kwargs.update(user=user, password=password)
    return make_conninfo(ADMIN_DSN, **kwargs)


def connect_as(user, password, database=DB):
    return psycopg.connect(dsn_for(database, user, password), autocommit=True, connect_timeout=5)


@pytest.fixture()
def db():
    vdb = VectorDB(dsn_for(DB), ADMIN_DSN, database=DB, protect=("postgres",))
    yield vdb
    try:
        with psycopg.connect(ADMIN_DSN, autocommit=True) as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{DB}" WITH (FORCE)')
            for role in ("vec_s1", "vec_s2"):
                conn.execute(f'DROP ROLE IF EXISTS "{role}"')
    except psycopg.Error:
        pass


def test_accounts_are_isolated(db):
    db.ensure_database()
    db.ensure_database()  # idempotent
    db.ensure_extension()
    assert db.is_ready()
    for _ in range(2):  # idempotent
        db.ensure_account("s1", "vec_s1", "pw1")
        db.ensure_account("s2", "vec_s2", "pw2")

    with connect_as("vec_s1", "pw1") as s1:
        # n8n's PGVector node runs this on every start; it must not fail for a plain role.
        s1.execute("CREATE EXTENSION IF NOT EXISTS vector")
        s1.execute("CREATE TABLE chunks (id serial, text text, metadata jsonb, embedding vector(3))")
        assert s1.execute("SELECT to_regclass('s1.chunks')").fetchone()[0] is not None
        s1.execute("INSERT INTO chunks (text, metadata, embedding) VALUES "
                   "('near', '{\"source\": \"a.pdf\"}', '[1,2,3]'), ('far', '{\"source\": \"b.pdf\"}', '[-9,9,-9]')")
        assert s1.execute("SELECT text FROM chunks ORDER BY embedding <=> '[1,2,3]'::vector LIMIT 1").fetchone()[0] == "near"
        with pytest.raises(psycopg.Error):
            s1.execute("CREATE ROLE x")
        with pytest.raises(psycopg.Error):
            s1.execute("COPY (SELECT 1) TO PROGRAM 'true'")
        with pytest.raises(psycopg.Error):
            s1.execute("CREATE TABLE public.x (a int)")

    with connect_as("vec_s2", "pw2") as s2:
        s2.execute("CREATE TABLE chunks (id serial, text text, metadata jsonb, embedding vector(3))")
        assert s2.execute("SELECT to_regclass('s2.chunks')").fetchone()[0] is not None
        with pytest.raises(psycopg.Error, match="permission denied"):
            s2.execute("SELECT * FROM s1.chunks")

    with pytest.raises(psycopg.Error):
        connect_as("vec_s1", "pw1", database="postgres")

    assert db.sources("s1") == {"a.pdf", "b.pdf"}
    db.delete_collection("s1")
    assert db.sources("s1") == set()
    assert db.sources("s2") == set()  # s2 has a table but no rows with a source
