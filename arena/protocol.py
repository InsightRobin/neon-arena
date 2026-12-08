"""Validation of messages coming from clients.

Never trust the client: every field is type-checked, clamped and
sanitised before it reaches the game. Anything unexpected is rejected.
"""

from __future__ import annotations

import json
import re

from . import config
from .entities import PlayerInput

NAME_RE = re.compile(r"[^A-Za-z0-9 _\-.]")
ROOM_RE = re.compile(r"^[A-Z0-9]{3,8}$")


class ProtocolError(ValueError):
    pass


def parse(raw: str) -> dict:
    if len(raw) > config.MAX_MESSAGE_BYTES:
        raise ProtocolError("message too large")
    try:
        msg = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ProtocolError("invalid JSON") from exc
    if not isinstance(msg, dict) or not isinstance(msg.get("type"), str):
        raise ProtocolError("message must be an object with a 'type'")
    return msg


def clean_name(value: object) -> str:
    name = NAME_RE.sub("", str(value or "")).strip()[:16]
    return name or "Player"


def clean_color(value: object) -> str:
    return value if value in config.COLORS else config.COLORS[0]


def clean_room(value: object) -> str | None:
    code = str(value or "").strip().upper()
    return code if ROOM_RE.match(code) else None


def _axis(value: object) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    if v != v:  # NaN
        return 0.0
    return max(-1.0, min(1.0, v))


def to_input(msg: dict) -> PlayerInput:
    return PlayerInput(
        up=msg.get("u") is True,
        down=msg.get("d") is True,
        left=msg.get("l") is True,
        right=msg.get("r") is True,
        shoot_x=_axis(msg.get("sx", 0)),
        shoot_y=_axis(msg.get("sy", 0)),
        dash=msg.get("dash") is True,
    )
