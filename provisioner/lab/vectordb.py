"""Minimal pgvector client. Every account gets its own login role and schema in a separate database; n8n's
PGVector Store node creates the table (with the vector size of the chosen embedding model) on first insert,
so we only prepare the database, roles and schemas, check readiness and drop schemas."""
from typing import Callable

import psycopg
from psycopg import sql


class VectorDBError(RuntimeError):
    pass


class VectorDB:
    def __init__(self, dsn: str, admin_dsn: str, database: str = "vectors",
                 protect: tuple[str, ...] = ("n8n", "litellm", "postgres"), connect: Callable | None = None):
        self._dsn = dsn
        self._admin_dsn = admin_dsn
        self._database = database
        self._protect = tuple(protect)
        self._connect = connect or psycopg.connect

    def _run(self, query, params=None, fetch: bool = False, admin: bool = False):
        dsn = self._admin_dsn if admin else self._dsn
        try:
            with self._connect(dsn, autocommit=True) as conn:
                cursor = conn.execute(query, params)
                return cursor.fetchall() if fetch else None
        except psycopg.Error as exc:
            raise VectorDBError(str(exc)[:200]) from exc

    def _database_exists(self, name: str) -> bool:
        return bool(self._run("SELECT 1 FROM pg_database WHERE datname = %s", (name,), fetch=True, admin=True))

    def ensure_database(self) -> None:
        """Create the vectors database and stop PUBLIC (every role) from connecting to it or to n8n's own."""
        if not self._database_exists(self._database):
            self._run(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(self._database)), admin=True)
        for name in dict.fromkeys((self._database, *self._protect)):
            if name == self._database or self._database_exists(name):
                self._run(sql.SQL("REVOKE CONNECT ON DATABASE {} FROM PUBLIC").format(sql.Identifier(name)), admin=True)
        self._run("REVOKE CREATE ON SCHEMA public FROM PUBLIC")

    def ensure_extension(self) -> None:
        self._run("CREATE EXTENSION IF NOT EXISTS vector")

    def ensure_account(self, schema: str, role: str, password: str) -> None:
        """Idempotently create the account's role (or reset its password) and its schema. CREATE/ALTER ROLE take
        no bound parameters, so identifiers and the password are composed client-side."""
        ident_role, ident_schema = sql.Identifier(role), sql.Identifier(schema)
        exists = self._run("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,), fetch=True, admin=True)
        if exists:
            self._run(sql.SQL("ALTER ROLE {} PASSWORD {}").format(ident_role, sql.Literal(password)), admin=True)
        else:
            self._run(sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}")
                      .format(ident_role, sql.Literal(password)), admin=True)
        self._run(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(self._database), ident_role),
                  admin=True)
        self._run(sql.SQL("ALTER ROLE {} SET search_path = {}, public").format(ident_role, ident_schema), admin=True)
        self._run(sql.SQL("CREATE SCHEMA IF NOT EXISTS {} AUTHORIZATION {}").format(ident_schema, ident_role))

    def is_ready(self) -> bool:
        try:
            return bool(self._run("SELECT 1 FROM pg_extension WHERE extname = 'vector'", fetch=True))
        except VectorDBError:
            return False

    def delete_collection(self, schema: str) -> None:
        self._run(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))

    def sources(self, schema: str) -> set[str]:
        """All distinct metadata.source values in an account's chunks table (empty if it doesn't exist yet)."""
        qualified = '"' + schema.replace('"', '""') + '".chunks'
        if not self._run("SELECT to_regclass(%s)", (qualified,), fetch=True)[0][0]:
            return set()
        rows = self._run(sql.SQL("SELECT DISTINCT metadata->>'source' FROM {}.{}")
                         .format(sql.Identifier(schema), sql.Identifier("chunks")), fetch=True)
        return {row[0] for row in rows if row[0]}
