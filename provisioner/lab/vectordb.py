"""Minimal pgvector client. n8n's PGVector Store node creates each account's table (with the vector size of the
chosen embedding model) on first insert, so we only enable the extension, check readiness and drop tables."""
from typing import Callable

import psycopg
from psycopg import sql


class VectorDBError(RuntimeError):
    pass


class VectorDB:
    def __init__(self, dsn: str, connect: Callable | None = None):
        self._dsn = dsn
        self._connect = connect or psycopg.connect

    def _run(self, query, params=None, fetch: bool = False):
        try:
            with self._connect(self._dsn, autocommit=True) as conn:
                cursor = conn.execute(query, params)
                return cursor.fetchall() if fetch else None
        except psycopg.Error as exc:
            raise VectorDBError(str(exc)[:200]) from exc

    def ensure_extension(self) -> None:
        self._run("CREATE EXTENSION IF NOT EXISTS vector")

    def is_ready(self) -> bool:
        try:
            return bool(self._run("SELECT 1 FROM pg_extension WHERE extname = 'vector'", fetch=True))
        except VectorDBError:
            return False

    def delete_collection(self, table: str) -> None:
        self._run(sql.SQL("DROP TABLE IF EXISTS {}").format(sql.Identifier(table)))

    def sources(self, table: str) -> set[str]:
        """All distinct metadata.source values in an account's table (empty if the table doesn't exist yet)."""
        if not self._run("SELECT to_regclass(%s)", (table,), fetch=True)[0][0]:
            return set()
        rows = self._run(sql.SQL("SELECT DISTINCT metadata->>'source' FROM {}").format(sql.Identifier(table)), fetch=True)
        return {row[0] for row in rows if row[0]}
