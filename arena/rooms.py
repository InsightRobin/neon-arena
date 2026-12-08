"""Rooms: one Game per room, each with its own async game loop.

A room's loop only runs while at least one human is connected, so idle
rooms cost nothing. Empty rooms are deleted.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from dataclasses import dataclass, field
from typing import Protocol

from . import config
from .game import Game

log = logging.getLogger("arena.rooms")

ROOM_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I confusion


class Connection(Protocol):
    async def send_text(self, data: str) -> None: ...


class RoomFullError(Exception):
    pass


@dataclass
class Room:
    code: str
    game: Game
    connections: dict[int, Connection] = field(default_factory=dict)
    task: asyncio.Task | None = None
    created_at: float = field(default_factory=time.time)

    @property
    def human_count(self) -> int:
        return len(self.connections)

    async def broadcast(self, payload: str) -> None:
        dead = []
        for pid, conn in list(self.connections.items()):
            try:
                await conn.send_text(payload)
            except Exception:  # client vanished mid-send
                dead.append(pid)
        for pid in dead:
            self.connections.pop(pid, None)
            self.game.remove_player(pid)

    async def run(self) -> None:
        """Fixed-timestep game loop: step the world, broadcast, sleep."""
        dt = 1.0 / config.TICK_RATE
        next_tick = time.perf_counter()
        log.info("room %s started", self.code)
        try:
            while self.connections:
                self.game.step(dt)
                await self.broadcast(json.dumps(self.game.snapshot(), separators=(",", ":")))
                next_tick += dt
                delay = next_tick - time.perf_counter()
                if delay < -0.25:            # we fell badly behind - don't spiral
                    next_tick = time.perf_counter()
                    delay = 0
                await asyncio.sleep(max(0.0, delay))
        finally:
            log.info("room %s stopped", self.code)


class RoomManager:
    def __init__(self) -> None:
        self.rooms: dict[str, Room] = {}

    def new_code(self) -> str:
        while True:
            code = "".join(secrets.choice(ROOM_ALPHABET) for _ in range(5))
            if code not in self.rooms:
                return code

    def get_or_create(self, code: str) -> Room:
        room = self.rooms.get(code)
        if room is None:
            if len(self.rooms) >= config.MAX_ROOMS:
                raise RoomFullError("server is full - try again later")
            room = Room(code=code, game=Game(room_code=code))
            self.rooms[code] = room
        return room

    def join(self, code: str, conn: Connection, name: str, color: str) -> tuple[Room, int]:
        room = self.get_or_create(code)
        if room.human_count >= config.MAX_HUMANS_PER_ROOM:
            raise RoomFullError("room is full")
        player = room.game.add_player(name, color)
        room.connections[player.id] = conn
        if room.task is None or room.task.done():
            room.task = asyncio.get_running_loop().create_task(room.run())
        return room, player.id

    def leave(self, room: Room, player_id: int) -> None:
        room.connections.pop(player_id, None)
        room.game.remove_player(player_id)
        if not room.connections:
            self.rooms.pop(room.code, None)

    def listing(self) -> list[dict]:
        return [
            {"code": r.code, "humans": r.human_count, "players": len(r.game.players)}
            for r in self.rooms.values()
        ]
