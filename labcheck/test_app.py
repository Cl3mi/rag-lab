import asyncio
import time

from aiohttp.test_utils import TestClient, TestServer

from app import make_app


def run(coro_fn):
    async def wrapper():
        async with TestClient(TestServer(make_app())) as client:
            await coro_fn(client)
    asyncio.run(wrapper())


def test_index_served():
    async def check(client):
        resp = await client.get("/lab-check/")
        assert resp.status == 200
        assert "RAG Lab network check" in await resp.text()
    run(check)


def test_whoami_prefers_forwarded_for():
    async def check(client):
        resp = await client.get("/lab-check/whoami", headers={"X-Forwarded-For": "10.1.2.3, 172.18.0.2"})
        assert (await resp.json())["client_ip"] == "10.1.2.3"
    run(check)


def test_websocket_echo():
    async def check(client):
        ws = await client.ws_connect("/lab-check/ws")
        await ws.send_str("ping")
        assert (await ws.receive()).data == "ping"
        await ws.close()
    run(check)


def test_sse_sends_three_events():
    async def check(client):
        start = time.monotonic()
        resp = await client.get("/lab-check/sse")
        assert resp.headers["Content-Type"].startswith("text/event-stream")
        assert (await resp.text()).count("data: tick") == 3
        assert time.monotonic() - start >= 1.5  # events are spaced out, so buffering proxies are detectable
    run(check)
