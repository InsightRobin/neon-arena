import json

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from arena import config
from arena.main import app, manager


@pytest.fixture()
def client():
    manager.rooms.clear()
    with TestClient(app) as c:
        yield c
    manager.rooms.clear()


def receive_until(ws, msg_type, limit=200):
    for _ in range(limit):
        msg = json.loads(ws.receive_text())
        if msg["type"] == msg_type:
            return msg
    raise AssertionError(f"never received {msg_type}")


def test_pages_and_security_headers(client):
    res = client.get("/")
    assert res.status_code == 200 and "NEON ARENA" in res.text
    assert "Content-Security-Policy" in res.headers
    assert client.get("/static/game.js").status_code == 200
    assert client.get("/api/health").json()["status"] == "ok"


def test_create_room(client):
    code = client.post("/api/rooms").json()["code"]
    assert len(code) == 5 and code.isalnum()


def test_join_and_receive_state(client):
    with client.websocket_connect("/ws/TEST1") as ws:
        ws.send_text(json.dumps({"type": "join", "name": "Robin", "color": config.COLORS[1]}))
        welcome = receive_until(ws, "welcome")
        assert welcome["room"] == "TEST1" and welcome["map"]["walls"]
        state = receive_until(ws, "state")
        me = next(p for p in state["players"] if p["id"] == welcome["id"])
        assert me["n"] == "Robin" and me["c"] == config.COLORS[1]
        assert len(state["players"]) == config.MIN_PLAYERS      # bots joined
        ws.send_text(json.dumps({"type": "input", "r": True, "sx": 1}))
        ws.send_text(json.dumps({"type": "ping", "t": 123}))
        assert receive_until(ws, "pong")["t"] == 123
        rooms = client.get("/api/rooms").json()["rooms"]
        assert rooms[0]["code"] == "TEST1" and rooms[0]["humans"] == 1
    # Room is cleaned up after the last human leaves.
    assert "TEST1" not in manager.rooms


def test_two_players_share_a_room(client):
    with client.websocket_connect("/ws/DUO") as a, client.websocket_connect("/ws/DUO") as b:
        a.send_text(json.dumps({"type": "join", "name": "A"}))
        b.send_text(json.dumps({"type": "join", "name": "B"}))
        receive_until(a, "welcome")
        receive_until(b, "welcome")
        for _ in range(5):
            state = receive_until(a, "state")
            names = {p["n"] for p in state["players"]}
            if {"A", "B"} <= names:
                break
        assert {"A", "B"} <= names


def test_invalid_room_rejected(client):
    with client.websocket_connect("/ws/bad-room!") as ws:
        with pytest.raises(WebSocketDisconnect):
            ws.receive_text()


def test_first_message_must_be_join(client):
    with client.websocket_connect("/ws/ABC") as ws:
        ws.send_text(json.dumps({"type": "input"}))
        with pytest.raises(WebSocketDisconnect):
            ws.receive_text()
