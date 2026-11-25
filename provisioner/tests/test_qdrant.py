import httpx

from lab.qdrant import QdrantClient


def test_delete_collection_ignores_missing():
    def handler(request):
        assert request.headers["api-key"] == "qk"
        assert request.url.path == "/collections/student01"
        return httpx.Response(404, json={"status": {"error": "Not found"}})

    QdrantClient("http://q", "qk", transport=httpx.MockTransport(handler)).delete_collection("student01")


def test_is_ready_checks_collections_with_key():
    def handler(request):
        return httpx.Response(200 if request.headers.get("api-key") == "qk" else 401, json={})

    assert QdrantClient("http://q", "qk", transport=httpx.MockTransport(handler)).is_ready() is True
    assert QdrantClient("http://q", "bad", transport=httpx.MockTransport(handler)).is_ready() is False


def test_delete_collection_raises_qdrant_error():
    import pytest
    from lab.qdrant import QdrantError

    def handler(request):
        return httpx.Response(500, json={})

    with pytest.raises(QdrantError):
        QdrantClient("http://q", "qk", transport=httpx.MockTransport(handler)).delete_collection("x")


def test_sources_pages_through_scroll():
    import json
    pages = {None: ([{"payload": {"metadata": {"source": "a.pdf"}}}, {"payload": {"metadata": {"source": "b.pdf"}}}], 7),
             7: ([{"payload": {"metadata": {"source": "a.pdf"}}}, {"payload": {}}], None)}

    def handler(request):
        assert request.url.path == "/collections/ragcheck/points/scroll"
        body = json.loads(request.content)
        assert body["with_payload"] == ["metadata"]
        points, nxt = pages[body.get("offset")]
        return httpx.Response(200, json={"result": {"points": points, "next_page_offset": nxt}})

    client = QdrantClient("http://q", "qk", transport=httpx.MockTransport(handler))
    assert client.sources("ragcheck") == {"a.pdf", "b.pdf"}
