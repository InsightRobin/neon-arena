"""The game simulation.

The server is *authoritative*: clients only send which keys are held, and
the server decides where everyone is, who got hit and who scored. This is
how real online games stop players cheating (e.g. teleporting or giving
themselves infinite health) - the client can't change the game state.

`Game.step()` advances the world by a fixed time slice and is completely
independent of networking, which makes it easy to unit-test.
"""

from __future__ import annotations

import math
import random

from . import config
from .bots import bot_input
from .entities import Bullet, Player, PlayerInput, PowerUp
from .physics import circles_overlap, clamp, normalise, push_circle_out_of_rect
from .world import SPAWN_POINTS, WALLS, H, W, is_free, random_free_point

STREAK_NAMES = {2: "DOUBLE KILL", 3: "TRIPLE KILL", 5: "RAMPAGE", 7: "UNSTOPPABLE", 10: "GODLIKE"}


class Game:
    def __init__(self, room_code: str = "PUBLIC", seed: int | None = None, fill_with_bots: bool = True):
        self.room_code = room_code
        self.rng = random.Random(seed)
        self.fill_with_bots = fill_with_bots
        self.time = 0.0
        self.players: dict[int, Player] = {}
        self.bullets: list[Bullet] = []
        self.powerups: list[PowerUp] = []
        self.events: list[dict] = []
        self._next_id = 1
        self.next_powerup_at = 2.0
        self.state = "playing"            # "playing" or "intermission"
        self.round_ends_at = config.ROUND_SECONDS
        self.intermission_ends_at = 0.0
        self.winner: str | None = None

    # ------------------------------------------------------------------ ids
    def _new_id(self) -> int:
        self._next_id += 1
        return self._next_id

    # -------------------------------------------------------------- players
    @property
    def humans(self) -> list[Player]:
        return [p for p in self.players.values() if not p.is_bot]

    @property
    def bots(self) -> list[Player]:
        return [p for p in self.players.values() if p.is_bot]

    def add_player(self, name: str, color: str, is_bot: bool = False) -> Player:
        player = Player(id=self._new_id(), name=name, color=color, is_bot=is_bot)
        self.players[player.id] = player
        self._spawn(player)
        self.events.append({"t": "join", "name": name})
        if not is_bot:
            self.balance_bots()
        return player

    def remove_player(self, player_id: int) -> None:
        player = self.players.pop(player_id, None)
        if player is None:
            return
        self.bullets = [b for b in self.bullets if b.owner_id != player_id]
        self.events.append({"t": "leave", "name": player.name})
        if not player.is_bot:
            self.balance_bots()

    def balance_bots(self) -> None:
        """Add or remove bots so the arena always feels busy."""
        if not self.fill_with_bots:
            return
        humans = len(self.humans)
        wanted = max(0, config.MIN_PLAYERS - humans) if humans else 0
        bots = self.bots
        while len(bots) > wanted:
            victim = bots.pop()
            self.players.pop(victim.id, None)
            self.bullets = [b for b in self.bullets if b.owner_id != victim.id]
        used = {b.name for b in bots}
        free_names = [n for n in config.BOT_NAMES if n not in used]
        self.rng.shuffle(free_names)
        while len(bots) < wanted and free_names:
            bot = Player(
                id=self._new_id(),
                name=free_names.pop(),
                color=self.rng.choice(config.COLORS),
                is_bot=True,
            )
            bot.bot_state["skill"] = self.rng.uniform(0.55, 0.9)
            self.players[bot.id] = bot
            self._spawn(bot)
            bots.append(bot)

    def set_input(self, player_id: int, inp: PlayerInput) -> None:
        player = self.players.get(player_id)
        if player is not None and not player.is_bot:
            player.input = inp

    def _spawn(self, player: Player) -> None:
        """Respawn at the spawn point furthest from other living players."""
        others = [p for p in self.players.values() if p.alive and p.id != player.id]
        candidates = [pt for pt in SPAWN_POINTS if is_free(pt[0], pt[1], config.PLAYER_RADIUS)]
        if others:
            def safety(pt):
                return min(math.hypot(pt[0] - o.x, pt[1] - o.y) for o in others)
            candidates.sort(key=safety, reverse=True)
            pick = self.rng.choice(candidates[:3])
        else:
            pick = self.rng.choice(candidates)
        player.x, player.y = pick
        player.vx = player.vy = 0.0
        player.hp = config.MAX_HP
        player.shield = 0.0
        player.alive = True
        player.effects.clear()
        player.protected_until = self.time + config.SPAWN_PROTECTION_SECONDS
        player.aim = math.atan2(H / 2 - player.y, W / 2 - player.x)

    # ----------------------------------------------------------------- tick
    def step(self, dt: float) -> None:
        self.time += dt

        if self.state == "intermission":
            if self.time >= self.intermission_ends_at:
                self._start_round()
            return

        for player in list(self.players.values()):
            if player.is_bot:
                player.input = bot_input(self, player)

        for player in self.players.values():
            if not player.alive:
                if self.time >= player.respawn_at:
                    self._spawn(player)
                continue
            self._move(player, dt)
            self._shoot(player)

        self._update_bullets(dt)
        self._update_powerups()
        self._check_round_end()

    def _move(self, p: Player, dt: float) -> None:
        mx, my = normalise(p.input.move_x, p.input.move_y)
        now = self.time

        if p.input.dash and now >= p.dash_ready_at and (mx or my):
            p.dash_until = now + config.DASH_SECONDS
            p.dash_ready_at = now + config.DASH_COOLDOWN_SECONDS
            p.dash_dir = (mx, my)
            self.events.append({"t": "dash", "x": round(p.x), "y": round(p.y), "c": p.color})

        if now < p.dash_until:
            p.vx = p.dash_dir[0] * config.DASH_SPEED
            p.vy = p.dash_dir[1] * config.DASH_SPEED
        else:
            speed = config.PLAYER_SPEED * (config.SPEED_BOOST if p.has_effect("speed", now) else 1.0)
            p.vx, p.vy = mx * speed, my * speed

        r = config.PLAYER_RADIUS
        p.x = clamp(p.x + p.vx * dt, r, W - r)
        p.y = clamp(p.y + p.vy * dt, r, H - r)
        for wall in WALLS:
            p.x, p.y = push_circle_out_of_rect(p.x, p.y, r, wall)

        if not (p.input.shoot_x or p.input.shoot_y) and (mx or my):
            p.aim = math.atan2(my, mx)

    def _shoot(self, p: Player) -> None:
        sx, sy = normalise(p.input.shoot_x, p.input.shoot_y)
        if not (sx or sy):
            return
        p.aim = math.atan2(sy, sx)
        cooldown = config.RAPID_FIRE_COOLDOWN if p.has_effect("rapid", self.time) else config.FIRE_COOLDOWN
        if self.time - p.last_shot < cooldown:
            return
        p.last_shot = self.time
        p.protected_until = min(p.protected_until, self.time)  # shooting ends spawn protection

        angles = [p.aim]
        if p.has_effect("triple", self.time):
            angles += [p.aim - config.TRIPLE_SHOT_SPREAD, p.aim + config.TRIPLE_SHOT_SPREAD]
        muzzle = config.PLAYER_RADIUS + config.BULLET_RADIUS + 2
        for a in angles:
            dx, dy = math.cos(a), math.sin(a)
            self.bullets.append(Bullet(
                id=self._new_id(),
                owner_id=p.id,
                x=p.x + dx * muzzle,
                y=p.y + dy * muzzle,
                vx=dx * config.BULLET_SPEED,
                vy=dy * config.BULLET_SPEED,
                expires_at=self.time + config.BULLET_LIFETIME,
                color=p.color,
            ))
        self.events.append({"t": "shot", "x": round(p.x), "y": round(p.y), "id": p.id})

    def _update_bullets(self, dt: float) -> None:
        survivors: list[Bullet] = []
        for b in self.bullets:
            # Sub-step fast bullets so they can't tunnel through thin walls.
            steps = 2
            hit = False
            for _ in range(steps):
                b.x += b.vx * dt / steps
                b.y += b.vy * dt / steps
                if self.time >= b.expires_at or not (0 <= b.x <= W and 0 <= b.y <= H):
                    hit = True
                    break
                if any(w.x <= b.x <= w.x + w.w and w.y <= b.y <= w.y + w.h for w in WALLS):
                    self.events.append({"t": "spark", "x": round(b.x), "y": round(b.y), "c": b.color})
                    hit = True
                    break
                victim = self._bullet_victim(b)
                if victim is not None:
                    self._damage(victim, b)
                    hit = True
                    break
            if not hit:
                survivors.append(b)
        self.bullets = survivors

    def _bullet_victim(self, b: Bullet) -> Player | None:
        for p in self.players.values():
            if p.id == b.owner_id or not p.alive or self.time < p.protected_until:
                continue
            if circles_overlap(b.x, b.y, config.BULLET_RADIUS, p.x, p.y, config.PLAYER_RADIUS):
                return p
        return None

    def _damage(self, victim: Player, bullet: Bullet) -> None:
        damage = float(config.BULLET_DAMAGE)
        if victim.shield > 0:
            absorbed = min(victim.shield, damage)
            victim.shield -= absorbed
            damage -= absorbed
        victim.hp -= damage
        self.events.append({"t": "hit", "x": round(bullet.x), "y": round(bullet.y), "id": victim.id, "c": victim.color})
        if victim.hp <= 0:
            self._kill(victim, self.players.get(bullet.owner_id))

    def _kill(self, victim: Player, killer: Player | None) -> None:
        victim.alive = False
        victim.hp = 0
        victim.deaths += 1
        victim.streak = 0
        victim.respawn_at = self.time + config.RESPAWN_SECONDS
        event = {"t": "kill", "victim": victim.name, "vid": victim.id, "x": round(victim.x), "y": round(victim.y), "c": victim.color}
        if killer is not None:
            killer.kills += 1
            killer.streak += 1
            killer.best_streak = max(killer.best_streak, killer.streak)
            event.update(killer=killer.name, kid=killer.id, streak=killer.streak, kc=killer.color)
            if killer.streak in STREAK_NAMES:
                event["announce"] = STREAK_NAMES[killer.streak]
        self.events.append(event)
        if self.rng.random() < config.DEATH_DROP_CHANCE and len(self.powerups) < config.MAX_POWERUPS + 2:
            self.powerups.append(PowerUp(self._new_id(), "health", victim.x, victim.y))

    def _update_powerups(self) -> None:
        if self.time >= self.next_powerup_at:
            self.next_powerup_at = self.time + config.POWERUP_SPAWN_SECONDS
            if len(self.powerups) < config.MAX_POWERUPS:
                x, y = random_free_point(self.rng, config.POWERUP_RADIUS)
                self.powerups.append(PowerUp(self._new_id(), self.rng.choice(config.POWERUP_KINDS), x, y))

        remaining = []
        for pu in self.powerups:
            taker = next(
                (p for p in self.players.values()
                 if p.alive and circles_overlap(pu.x, pu.y, config.POWERUP_RADIUS, p.x, p.y, config.PLAYER_RADIUS)),
                None,
            )
            if taker is None:
                remaining.append(pu)
                continue
            self._apply_powerup(taker, pu.kind)
            self.events.append({"t": "pickup", "kind": pu.kind, "id": taker.id, "x": round(pu.x), "y": round(pu.y)})
        self.powerups = remaining

    def _apply_powerup(self, p: Player, kind: str) -> None:
        if kind == "health":
            p.hp = min(config.MAX_HP, p.hp + config.HEALTH_PACK_HP)
        elif kind == "shield":
            p.shield = config.SHIELD_HP
            p.effects["shield"] = self.time + config.EFFECT_SECONDS["shield"]
        else:
            p.effects[kind] = self.time + config.EFFECT_SECONDS[kind]
        if p.shield > 0 and not p.has_effect("shield", self.time):
            p.shield = 0.0

    # --------------------------------------------------------------- rounds
    def _check_round_end(self) -> None:
        # Expire shields whose timer ran out.
        for p in self.players.values():
            if p.shield > 0 and not p.has_effect("shield", self.time):
                p.shield = 0.0
        leader = max(self.players.values(), key=lambda p: (p.kills, -p.deaths), default=None)
        if leader is None:
            return
        if leader.kills >= config.KILLS_TO_WIN or self.time >= self.round_ends_at:
            self.state = "intermission"
            self.winner = leader.name if leader.kills > 0 else None
            self.intermission_ends_at = self.time + config.INTERMISSION_SECONDS
            self.bullets.clear()
            self.events.append({"t": "round_over", "winner": self.winner})

    def _start_round(self) -> None:
        self.state = "playing"
        self.winner = None
        self.round_ends_at = self.time + config.ROUND_SECONDS
        self.powerups.clear()
        for p in self.players.values():
            p.kills = p.deaths = p.streak = 0
            self._spawn(p)
        self.events.append({"t": "round_start"})

    # ------------------------------------------------------------- snapshot
    def snapshot(self) -> dict:
        """Compact JSON-friendly view of the world, sent to every client each tick."""
        now = self.time
        events, self.events = self.events, []
        remaining = self.intermission_ends_at if self.state == "intermission" else self.round_ends_at
        return {
            "type": "state",
            "t": round(now, 3),
            "players": [
                {
                    "id": p.id,
                    "n": p.name,
                    "c": p.color,
                    "x": round(p.x, 1),
                    "y": round(p.y, 1),
                    "a": round(p.aim, 2),
                    "hp": round(p.hp),
                    "sh": round(p.shield),
                    "alive": p.alive,
                    "k": p.kills,
                    "d": p.deaths,
                    "bs": p.best_streak,
                    "bot": p.is_bot,
                    "prot": now < p.protected_until,
                    "dash": round(max(0.0, p.dash_ready_at - now), 2),
                    "rsp": round(max(0.0, p.respawn_at - now), 1) if not p.alive else 0,
                    "fx": {k: round(v - now, 1) for k, v in p.effects.items() if v > now},
                }
                for p in self.players.values()
            ],
            "bullets": [[round(b.x), round(b.y), b.color] for b in self.bullets],
            "powerups": [{"id": u.id, "k": u.kind, "x": round(u.x), "y": round(u.y)} for u in self.powerups],
            "events": events,
            "round": {
                "state": self.state,
                "remaining": round(max(0.0, remaining - now)),
                "winner": self.winner,
                "kills_to_win": config.KILLS_TO_WIN,
            },
        }

    def map_info(self) -> dict:
        return {
            "width": W,
            "height": H,
            "walls": [w.to_list() for w in WALLS],
            "player_radius": config.PLAYER_RADIUS,
            "bullet_radius": config.BULLET_RADIUS,
            "powerup_radius": config.POWERUP_RADIUS,
            "tick_rate": config.TICK_RATE,
            "max_hp": config.MAX_HP,
            "dash_cooldown": config.DASH_COOLDOWN_SECONDS,
        }
