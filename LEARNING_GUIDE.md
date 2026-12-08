# 📘 Neon Arena: Learning Guide

This guide explains **how every part of the game works**, in the order you'd read
the code. Read it once and you'll be able to explain the project confidently in an
interview. Each section ends with questions you might be asked.

---

## 1. The big idea: the authoritative server

Online games have one big problem: **you can't trust the player's computer**. If
the browser decided where the player was or who got hit, anyone could open the
developer tools and give themselves infinite health.

So Neon Arena splits the work:

| Browser (client) | Python (server) |
|---|---|
| Reads the keyboard | Owns the *true* game state |
| Sends "W and → are held" | Moves everyone and checks collisions |
| Draws whatever the server says | Decides hits, kills, scores and power-ups |

The client never says "I'm at x=500". It only says which keys are held. That's the
whole anti-cheat strategy, and it's how big real-time games work.

**Interview Q:** *How does your game prevent cheating?*
> The server is authoritative. Clients only send inputs, the server simulates
> everything, and every message is validated and clamped (`protocol.py`). A hacked
> client can only press keys faster, and the rate limiter and weapon cooldowns
> handle that.

---

## 2. How the code is organised

```
main.py      ← receives connections (the "front door")
  └ rooms.py ← one game loop per room
      └ game.py   ← the simulation (pure Python, no networking)
          ├ bots.py     ← AI decides bot inputs
          ├ physics.py  ← collision maths
          ├ world.py    ← the map
          └ entities.py ← data classes for Player, Bullet, PowerUp
```

`game.py` knows nothing about networking. That separation means the tests can run
thousands of game ticks in milliseconds without starting a server (`tests/test_game.py`).

---

## 3. The game loop (`rooms.py`)

Games run as a loop: **update → send → wait → repeat**, 30 times per second (the *tick rate*).

```python
while self.connections:
    self.game.step(dt)                  # advance the world by 1/30 s
    await self.broadcast(snapshot)      # send the result to everyone
    await asyncio.sleep(delay)          # wait until the next tick
```

Key points:
- **Fixed timestep.** Each step is exactly 1/30 s, so physics behaves the same on any machine.
- **Catch-up protection.** If the server falls far behind, it resets the schedule instead of running hundreds of ticks at once.
- **asyncio.** One Python process handles many players at once. While it waits for network traffic, it gets on with other work.
- The loop **stops when the last human leaves**, so empty rooms cost nothing.

**Interview Q:** *Why a fixed timestep instead of using the real time between frames?*
> It makes the simulation deterministic and stable. Variable timesteps cause bugs
> like bullets passing through walls on a laggy frame.

---

## 4. One tick of the simulation (`game.py → step()`)

1. **Bots think:** each bot's `PlayerInput` comes from `bot_input()`.
2. **Respawn** any dead player whose timer is up, at the spawn point *furthest from enemies*.
3. **Move** each player:
   - Turn WASD into a direction and **normalise** it, so moving diagonally isn't √2 ≈ 1.41× faster.
   - Apply dash or speed-boost multipliers.
   - Push the player back out of any wall it overlaps (`push_circle_out_of_rect`).
4. **Shoot** if an arrow key is held and the weapon cooldown has passed.
5. **Move bullets** in 2 small sub-steps, so a fast bullet can't skip over a thin wall between ticks.
6. **Hits:** a bullet touching a player does damage. Shields absorb damage first.
7. **Power-ups:** spawn on a timer, and are applied when a player touches one.
8. **Round end:** first to 15 kills, or when the 3-minute timer runs out.

Then `snapshot()` packs the world into compact JSON. The keys are short (`"n"` for name,
`"hp"` for health) because this goes to every player 30 times a second.

---

## 5. Collision maths (`physics.py`)

**Circle vs circle** (bullet hits player): they overlap when the distance between
their centres is ≤ r1 + r2. The code compares squared distances to skip the slow square root.

**Circle vs rectangle** (player vs wall):
1. Find the point on the rectangle closest to the circle's centre by clamping x and y to the rectangle's edges.
2. If that point is closer than the radius, the shapes overlap.
3. Push the circle out along the line from that point, by the amount of overlap.

**Line of sight** (can a bot see you?): the **Liang–Barsky** algorithm checks
whether the line from bot to target passes through any wall rectangle.

**Interview Q:** *What's tunnelling and how did you prevent it?*
> When something moves so fast that it's on one side of a wall in one tick and the
> other side in the next, so a collision is never detected. I sub-step bullet movement.

---

## 6. The bots (`bots.py`)

Bots produce **the same input a human would**: key presses plus a shoot direction.
They obey exactly the same rules, so the AI isn't cheating.

The decision logic is a simple **state machine**:

```
hp < 40 and a health pack within 700px?  → go and grab it
an enemy within range and visible?       → fight
    too far   → close in
    too close → back off
    just right→ circle-strafe (switching direction at random)
    shoot with LEAD: aim where the target WILL be (target velocity × bullet travel time)
nothing to do                            → wander to random points
```

Each bot has a random **skill** value (0.55–0.9) that controls aim accuracy, so
some bots are better than others. `_steer()` tests a few directions ahead and
picks one that doesn't run into a wall.

---

## 7. Networking (`main.py`, `protocol.py`)

**WebSockets** keep a two-way connection open, so the server can push updates
instantly. Normal web requests only work when the client asks.

The message flow:
```
client → {"type":"join","name":"Robin","color":"#00f0ff"}
server → {"type":"welcome","id":7,"room":"PUBLIC","map":{...}}
server → {"type":"state", ...}   (30× per second)
client → {"type":"input","u":true,"r":false,"sx":1,"sy":0,"dash":false}
client → {"type":"ping","t":123.4}  → server → {"type":"pong","t":123.4}
```

**Security checks** on every connection:
| Check | Why |
|---|---|
| Message size ≤ 1 KB | Stops memory-exhaustion attacks |
| ≤ 60 messages per second | Stops flooding (a basic denial-of-service defence) |
| First message must be `join` within 10 s | Kicks idle or junk connections |
| Names filtered to `A-Z 0-9 _ - .`, max 16 characters | Prevents injection and abuse |
| Colours must come from an allow-list | Prevents injecting arbitrary values |
| Input values type-checked and clamped to −1..1 (NaN rejected) | A hacked client can't send `sx: 9999` |
| Room codes must match `^[A-Z0-9]{3,8}$` | Path and injection safety |
| Room and player caps | Resource limits |

The page also sends a **Content-Security-Policy** header, which stops injected
scripts from running. The client builds the kill feed with `textContent` (never
`innerHTML`), so a player named `<script>` can't attack other players.

**Interview Q:** *Why WebSockets and not normal HTTP requests?*
> HTTP is request/response, so the client would have to keep polling. WebSockets
> hold one open two-way connection with very little overhead per message, which is
> essential when updates go out 30 times a second.

---

## 8. Smooth movement on the client (`game.js`)

Snapshots arrive every ~33 ms. Drawing them directly would make movement look
jerky, especially when packets arrive unevenly. The fix is **snapshot interpolation**:

1. Keep a short buffer of recent snapshots.
2. Draw the world **80 ms in the past**.
3. Find the two snapshots either side of that moment and **blend** (lerp) each player's position between them.

The cost is a small, constant delay; the benefit is smooth motion. Angles blend the
shortest way round, and there's no blending across a respawn (that would draw a
streak across the map).

**What's missing (good to mention):** *client-side prediction*. The client could
move your own player instantly while it waits for the server, then correct any
difference. It's on the roadmap, and saying so shows you understand the trade-off.

---

## 9. Rendering and effects

- The **static map** (grid and glowing walls) is drawn **once** to an off-screen canvas, then copied each frame. That's much faster than redrawing glow effects 60 times a second.
- The **camera** follows you with easing and stays inside the arena.
- The **glow** comes from drawing each item twice: a big faint circle plus a small bright one. It's cheap compared with canvas `shadowBlur`.
- **Particles** are small squares with velocity and lifetime, drawn with additive blending (`"lighter"`) for the neon look.
- **Sound** is synthesised live with the Web Audio API, so the game needs no audio files.
- The **HUD** (leaderboard, health) updates 10 times a second instead of every frame, to avoid unnecessary page updates.

---

## 10. Testing

| File | What it tests |
|---|---|
| `test_physics.py` | collision maths, line of sight |
| `test_game.py` | movement, walls, diagonal speed, cooldowns, damage, shields, spawn protection, respawn, rounds, bots actually score |
| `test_protocol.py` | malicious and garbage input is rejected or sanitised |
| `test_server.py` | real WebSocket sessions: join, receive state, two players in one room, bad room codes, room clean-up |

The game logic is separate from networking, so most tests just call `game.step()` directly.

---

## 11. Talking points for your CV and interviews

- *"Built a real-time multiplayer game server in Python with FastAPI, asyncio and
  WebSockets, using an authoritative-server model to prevent cheating."*
- *"Implemented collision detection (circle–rectangle, Liang–Barsky line clipping),
  a fixed-timestep simulation and snapshot interpolation."*
- *"Designed AI opponents with a state machine, predictive aiming and obstacle avoidance."*
- *"Applied secure coding: input validation, rate limiting, CSP headers, XSS-safe
  rendering and least-privilege containers."*
- *"29 automated tests at 95% coverage, CI on GitHub Actions, deployed with Docker on Render."*

## 12. Ideas to extend it yourself

1. **Easy:** change values in `config.py` (try `BULLET_DAMAGE = 35`) or add a new bot name.
2. **Medium:** add a new power-up such as "invisibility". Add it to `POWERUP_KINDS`, handle it in `_apply_powerup`, and style it in `game.js`.
3. **Medium:** design a new map in `world.py`.
4. **Hard:** add client-side prediction for your own player.
5. **Hard:** save best scores to a database and show an all-time leaderboard.
