"""Minimal Qdrant client. Collections are created by n8n's Qdrant node on first insert
(with the vector size of the chosen embedding model), so we only check and delete."""
import httpx


class QdrantError(RuntimeError):
    pass


class QdrantClient:
    def __init__(self, base_url: str, api_key: str, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(base_url=base_url, transport=transport, timeout=30, headers={"api-key": api_key})

    def is_ready(self) -> bool:
        try:
            return self._http.get("/collections").status_code == 200
        except httpx.HTTPError:
            return False

    def delete_collection(self, name: str) -> None:
        response = self._http.delete(f"/collections/{name}")
        if response.status_code not in (200, 404):
            raise QdrantError(f"Deleting collection {name} failed: {response.status_code} {response.text[:200]}")
