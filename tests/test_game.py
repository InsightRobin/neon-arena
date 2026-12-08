import math

from arena import config
from arena.entities import Bullet, PlayerInput
from arena.game import Game
from arena.physics import circle_rect_overlap
from arena.world import SPAWN_POINTS, WALLS, is_free

DT = 1 / config.TICK_RATE


def run(game, seconds):
    for _ in range(int(seconds * config.TICK_RATE)):
        game.step(DT)


def solo_game():
    """A game with no bots so tests are deterministic."""
    return Game(seed=1, fill_with_bots=False)


def test_spawn_points_are_valid():
    assert all(is_free(x, y, config.PLAYER_RADIUS) for x, y in SPAWN_POINTS)


def test_bots_fill_and_leave():
    g = Game(seed=1)
    human = g.add_player("Robin", config.COLORS[0])
    assert len(g.players) == config.MIN_PLAYERS
    assert len(g.bots) == config.MIN_PLAYERS - 1
    g.remove_player(human.id)
    assert len(g.players) == 0


def test_movement_and_walls():
    g = solo_game()
    p = g.add_player("A", config.COLORS[0])
    start = (p.x, p.y)
    g.set_input(p.id, PlayerInput(right=True))
    run(g, 0.5)
    assert p.x != start[0] or p.y != start[1]
    # Hold a direction for a long time: must never end up inside a wall or outside the arena.
    for keys in ({"down": True}, {"left": True}, {"up": True, "right": True}):
        g.set_input(p.id, PlayerInput(**keys))
        run(g, 4)
        assert not any(circle_rect_overlap(p.x, p.y, config.PLAYER_RADIUS - 0.5, w) for w in WALLS)
        assert config.PLAYER_RADIUS <= p.x <= config.ARENA_WIDTH - config.PLAYER_RADIUS


def test_diagonal_is_not_faster():
    g = solo_game()
    p = g.add_player("A", config.COLORS[0])
    p.x, p.y = 1200, 300
    g.set_input(p.id, PlayerInput(down=True, right=True))
    g.step(DT)
    assert math.hypot(p.vx, p.vy) <= config.PLAYER_SPEED + 1e-6


def test_shooting_respects_cooldown():
    g = solo_game()
    p = g.add_player("A", config.COLORS[0])
    g.set_input(p.id, PlayerInput(shoot_x=1))
    run(g, 1.0)
    expected = int(1.0 / config.FIRE_COOLDOWN) + 1
    shots = sum(1 for e in g.snapshot()["events"] if e["t"] == "shot")
    assert 1 <= shots <= expected


def test_bullet_damages_and_kills():
    g = solo_game()
    a = g.add_player("A", config.COLORS[0])
    b = g.add_player("B", config.COLORS[1])
    b.protected_until = 0
    for _ in range(5):
        g.bullets.append(Bullet(g._new_id(), a.id, b.x, b.y, 0, 0, g.time + 1, a.color))
        g._update_bullets(0.0)
    assert not b.alive and b.deaths == 1
    assert a.kills == 1 and a.streak == 1
    kills = [e for e in g.snapshot()["events"] if e["t"] == "kill"]
    assert kills and kills[0]["killer"] == "A"


def test_spawn_protection_blocks_damage():
    g = solo_game()
    a = g.add_player("A", config.COLORS[0])
    b = g.add_player("B", config.COLORS[1])
    g.bullets.append(Bullet(g._new_id(), a.id, b.x, b.y, 0, 0, g.time + 1, a.color))
    g._update_bullets(0.0)
    assert b.hp == config.MAX_HP


def test_shield_absorbs_damage():
    g = solo_game()
    a = g.add_player("A", config.COLORS[0])
    b = g.add_player("B", config.COLORS[1])
    b.protected_until = 0
    g._apply_powerup(b, "shield")
    g.bullets.append(Bullet(g._new_id(), a.id, b.x, b.y, 0, 0, g.time + 1, a.color))
    g._update_bullets(0.0)
    assert b.hp == config.MAX_HP
    assert b.shield == config.SHIELD_HP - config.BULLET_DAMAGE


def test_respawn_after_delay():
    g = solo_game()
    p = g.add_player("A", config.COLORS[0])
    g._kill(p, None)
    run(g, config.RESPAWN_SECONDS - 0.5)
    assert not p.alive
    run(g, 1.0)
    assert p.alive and p.hp == config.MAX_HP


def test_round_ends_at_kill_target_and_resets():
    g = solo_game()
    a = g.add_player("A", config.COLORS[0])
    g.add_player("B", config.COLORS[1])
    a.kills = config.KILLS_TO_WIN
    g.step(DT)
    assert g.state == "intermission" and g.winner == "A"
    run(g, config.INTERMISSION_SECONDS + 0.5)
    assert g.state == "playing" and a.kills == 0


def test_bot_match_runs_and_bots_score():
    g = Game(seed=7)
    g.add_player("Idle human", config.COLORS[0])
    run(g, 60)
    assert sum(p.kills for p in g.players.values()) > 0


def test_snapshot_is_json_serialisable():
    import json
    g = Game(seed=3)
    g.add_player("A", config.COLORS[0])
    run(g, 2)
    data = json.loads(json.dumps(g.snapshot()))
    assert data["type"] == "state" and len(data["players"]) == config.MIN_PLAYERS
