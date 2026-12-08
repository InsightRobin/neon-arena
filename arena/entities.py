"""Game objects. Plain dataclasses - all behaviour lives in game.py."""

from __future__ import annotations

from dataclasses import dataclass, field

from . import config


@dataclass
class PlayerInput:
    up: bool = False
    down: bool = False
    left: bool = False
    right: bool = False
    shoot_x: float = 0.0   # shooting direction, each axis -1..1
    shoot_y: float = 0.0
    dash: bool = False

    @property
    def move_x(self) -> float:
        return float(self.right) - float(self.left)

    @property
    def move_y(self) -> float:
        return float(self.down) - float(self.up)


@dataclass
class Player:
    id: int
    name: str
    color: str
    is_bot: bool = False
    x: float = 0.0
    y: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    aim: float = 0.0
    hp: float = config.MAX_HP
    shield: float = 0.0
    alive: bool = True
    respawn_at: float = 0.0
    protected_until: float = 0.0
    kills: int = 0
    deaths: int = 0
    streak: int = 0
    best_streak: int = 0
    last_shot: float = -999.0
    dash_until: float = 0.0
    dash_ready_at: float = 0.0
    dash_dir: tuple[float, float] = (0.0, 0.0)
    effects: dict[str, float] = field(default_factory=dict)  # effect -> expiry time
    input: PlayerInput = field(default_factory=PlayerInput)
    # Bot-only memory (ignored for humans)
    bot_state: dict = field(default_factory=dict)

    def has_effect(self, name: str, now: float) -> bool:
        return self.effects.get(name, 0.0) > now


@dataclass
class Bullet:
    id: int
    owner_id: int
    x: float
    y: float
    vx: float
    vy: float
    expires_at: float
    color: str


@dataclass
class PowerUp:
    id: int
    kind: str
    x: float
    y: float
