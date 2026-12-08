"""AI opponents.

Each bot produces the same `PlayerInput` a human would, so bots follow
exactly the same rules as players (no cheating AI). The behaviour is a
small state machine:

    low health + health pack nearby  ->  go and get it
    enemy visible                    ->  keep a fighting distance, strafe, shoot
    nothing to do                    ->  wander to random points
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from . import config
from .entities import Player, PlayerInput
from .physics import distance, has_line_of_sight, normalise
from .world import WALLS, is_free, random_free_point

if TYPE_CHECKING:
    from .game import Game

FIGHT_RANGE = 650
PREFERRED_DISTANCE = 300


def _pick_target(game: "Game", bot: Player) -> Player | None:
    best, best_score = None, float("inf")
    for p in game.players.values():
        if p.id == bot.id or not p.alive or game.time < p.protected_until:
            continue
        d = distance(bot.x, bot.y, p.x, p.y)
        score = d * (0.8 if not p.is_bot else 1.0)   # slight preference for humans
        if score < best_score:
            best, best_score = p, score
    return best


def _steer(bot: Player, dx: float, dy: float) -> tuple[float, float]:
    """Turn the desired direction away from walls by testing a step ahead."""
    dx, dy = normalise(dx, dy)
    if not (dx or dy):
        return 0.0, 0.0
    look = config.PLAYER_RADIUS * 2.2
    for angle in (0, 0.6, -0.6, 1.2, -1.2, 1.9, -1.9):
        ca, sa = math.cos(angle), math.sin(angle)
        tx, ty = dx * ca - dy * sa, dx * sa + dy * ca
        if is_free(bot.x + tx * look, bot.y + ty * look, config.PLAYER_RADIUS):
            return tx, ty
    return -dx, -dy


def _to_keys(dx: float, dy: float) -> tuple[bool, bool, bool, bool]:
    """Convert a direction into WASD presses like a human would."""
    threshold = 0.38
    return dy < -threshold, dy > threshold, dx < -threshold, dx > threshold


def bot_input(game: "Game", bot: Player) -> PlayerInput:
    if not bot.alive:
        return PlayerInput()

    mem = bot.bot_state
    skill = mem.setdefault("skill", 0.7)
    rng = game.rng
    move_x = move_y = 0.0
    shoot_x = shoot_y = 0.0
    dash = False

    # 1) Low on health: grab the nearest health pack if it's close.
    health_packs = [u for u in game.powerups if u.kind == "health"]
    target = _pick_target(game, bot)
    if bot.hp < 40 and health_packs:
        pack = min(health_packs, key=lambda u: distance(bot.x, bot.y, u.x, u.y))
        if distance(bot.x, bot.y, pack.x, pack.y) < 700:
            move_x, move_y = pack.x - bot.x, pack.y - bot.y

    # 2) Fight.
    if target is not None:
        d = distance(bot.x, bot.y, target.x, target.y)
        visible = d < FIGHT_RANGE and has_line_of_sight(bot.x, bot.y, target.x, target.y, WALLS)
        if not (move_x or move_y):
            to_x, to_y = target.x - bot.x, target.y - bot.y
            if not visible:
                move_x, move_y = to_x, to_y                       # hunt
            elif d > PREFERRED_DISTANCE + 90:
                move_x, move_y = to_x, to_y                       # close in
            elif d < PREFERRED_DISTANCE - 90:
                move_x, move_y = -to_x, -to_y                     # back off
            else:
                if game.time >= mem.get("strafe_switch", 0):
                    mem["strafe"] = rng.choice((-1, 1))
                    mem["strafe_switch"] = game.time + rng.uniform(0.8, 2.0)
                s = mem.get("strafe", 1)
                move_x, move_y = -to_y * s, to_x * s              # circle-strafe
        if visible:
            # Lead the shot: aim where the target will be when the bullet arrives.
            travel = d / config.BULLET_SPEED
            aim_x = target.x + target.vx * travel * skill
            aim_y = target.y + target.vy * travel * skill
            error = (1.0 - skill) * 0.35
            angle = math.atan2(aim_y - bot.y, aim_x - bot.x) + rng.uniform(-error, error)
            if rng.random() < 0.55 + skill * 0.4:
                shoot_x, shoot_y = math.cos(angle), math.sin(angle)
            if d < 180 and rng.random() < 0.03:
                dash = True

    # 3) Wander.
    if not (move_x or move_y):
        goal = mem.get("wander")
        if goal is None or distance(bot.x, bot.y, *goal) < 60 or game.time >= mem.get("wander_until", 0):
            goal = random_free_point(rng, config.PLAYER_RADIUS)
            mem["wander"] = goal
            mem["wander_until"] = game.time + 6
        move_x, move_y = goal[0] - bot.x, goal[1] - bot.y

    move_x, move_y = _steer(bot, move_x, move_y)
    up, down, left, right = _to_keys(move_x, move_y)
    return PlayerInput(up=up, down=down, left=left, right=right, shoot_x=shoot_x, shoot_y=shoot_y, dash=dash)
