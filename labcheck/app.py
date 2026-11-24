"""Serves /lab-check: a page students' browsers open to test reachability,
WebSockets and server-sent events through whatever network sits in between."""
import asyncio
from pathlib import Path

from aiohttp import WSMsgType, web

PREFIX = "/lab-check"
STATIC = Path(__file__).parent / "static"


async def index(request: web.Request) -> web.FileResponse:
    return web.FileResponse(STATIC / "index.html")


async def redirect_to_index(request: web.Request) -> web.Response:
    raise web.HTTPFound(f"{PREFIX}/")


async def whoami(request: web.Request) -> web.Response:
    forwarded = request.headers.get("X-Forwarded-For", "")
    return web.json_response({"client_ip": forwarded.split(",")[0].strip() or request.remote})


async def ws_echo(request: web.Request) -> web.WebSocketResponse:
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    async for msg in ws:
        if msg.type == WSMsgType.TEXT:
            await ws.send_str(msg.data)
    return ws


async def sse(request: web.Request) -> web.StreamResponse:
    response = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache"})
    await response.prepare(request)
    for i in range(3):
        await response.write(f"data: tick {i}\n\n".encode())
        await asyncio.sleep(1.0)
    await response.write_eof()
    return response


def make_app() -> web.Application:
    app = web.Application()
    app.router.add_get(PREFIX, redirect_to_index)
    app.router.add_get(f"{PREFIX}/", index)
    app.router.add_get(f"{PREFIX}/whoami", whoami)
    app.router.add_get(f"{PREFIX}/ws", ws_echo)
    app.router.add_get(f"{PREFIX}/sse", sse)
    return app


if __name__ == "__main__":
    web.run_app(make_app(), port=8080)
