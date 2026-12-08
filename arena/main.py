"""FastAPI web server: serves the game page and the WebSocket endpoint.

Run locally with:
    uvicorn arena.main:app --reload
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, config
from .protocol import ProtocolError, clean_color, clean_name, clean_room, parse, to_input
from .rooms import RoomFullError, RoomManager

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("arena")

STATIC = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(title="Neon Arena", version=__version__, docs_url="/api/docs")
app.mount("/static", StaticFiles(directory=STATIC), name="static")
manager = RoomManager()


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self' data:; connect-src 'self' ws: wss:"
    )
    return response


@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
async def health():
    return {"status": "ok", "version": __version__, "rooms": len(manager.rooms)}


@app.get("/api/rooms")
async def list_rooms():
    return {"rooms": manager.listing()}


@app.post("/api/rooms")
async def create_room():
    if len(manager.rooms) >= config.MAX_ROOMS:
        return JSONResponse({"error": "server is full"}, status_code=503)
    return {"code": manager.new_code()}


@app.websocket("/ws/{room_code}")
async def play(websocket: WebSocket, room_code: str):
    await websocket.accept()
    code = clean_room(room_code)
    if code is None:
        await websocket.close(code=4400, reason="invalid room code")
        return

    # 1) The first message must be a join, within a time limit.
    try:
        raw = await asyncio.wait_for(websocket.receive_text(), timeout=config.JOIN_TIMEOUT_SECONDS)
        msg = parse(raw)
        if msg["type"] != "join":
            raise ProtocolError("expected join")
        room, player_id = manager.join(code, websocket, clean_name(msg.get("name")), clean_color(msg.get("color")))
    except (asyncio.TimeoutError, ProtocolError, WebSocketDisconnect) as exc:
        log.info("join rejected: %s", exc)
        try:
            await websocket.close(code=4400, reason="bad join")
        except RuntimeError:
            pass
        return
    except RoomFullError as exc:
        await websocket.send_text(json.dumps({"type": "error", "message": str(exc)}))
        await websocket.close(code=4403)
        return

    await websocket.send_text(json.dumps({
        "type": "welcome",
        "id": player_id,
        "room": code,
        "map": room.game.map_info(),
    }))

    # 2) Then a stream of inputs, rate-limited.
    window_start, count = time.monotonic(), 0
    try:
        while True:
            raw = await websocket.receive_text()
            count += 1
            now = time.monotonic()
            if now - window_start >= 1.0:
                window_start, count = now, 1
            if count > config.MAX_MESSAGES_PER_SECOND:
                log.warning("rate limit hit in room %s - disconnecting", code)
                await websocket.close(code=4429, reason="too many messages")
                break
            try:
                msg = parse(raw)
            except ProtocolError:
                continue
            if msg["type"] == "input":
                room.game.set_input(player_id, to_input(msg))
            elif msg["type"] == "ping":
                await websocket.send_text(json.dumps({"type": "pong", "t": msg.get("t")}))
    except WebSocketDisconnect:
        pass
    finally:
        manager.leave(room, player_id)
