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

    def sources(self, collection: str) -> set[str]:
        """All distinct metadata.source values in a collection (pages through /points/scroll)."""
        found: set[str] = set()
        offset = None
        while True:
            body = {"limit": 256, "with_payload": ["metadata"], "with_vector": False}
            if offset is not None:
                body["offset"] = offset
            response = self._http.post(f"/collections/{collection}/points/scroll", json=body)
            if response.status_code != 200:
                raise QdrantError(f"Scrolling collection {collection} failed: {response.status_code} {response.text[:200]}")
            result = response.json()["result"]
            for point in result["points"]:
                source = ((point.get("payload") or {}).get("metadata") or {}).get("source")
                if source:
                    found.add(source)
            offset = result.get("next_page_offset")
            if offset is None:
                return found
