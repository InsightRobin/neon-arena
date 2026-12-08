# ⚡ NEON ARENA

**A real-time online multiplayer arena shooter with an authoritative Python game server.**

[![CI](https://github.com/InsightRobin/neon-arena/actions/workflows/ci.yml/badge.svg)](https://github.com/InsightRobin/neon-arena/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-WebSockets-009688)
![Tests](https://img.shields.io/badge/tests-29%20passing-brightgreen)
![Coverage](https://img.shields.io/badge/coverage-95%25-brightgreen)
![License](https://img.shields.io/badge/license-MIT-green)

🎮 **Play it live:** https://neon-arena-ksaa.onrender.com

Jump into a neon arena with friends, or with AI bots if nobody's online, and battle in fast
top-down rounds. Grab power-ups, chain kill streaks and be the first to 15 kills.

![Gameplay](docs/gameplay.png)

<p align="center"><img src="docs/lobby.png" width="600" alt="Lobby"></p>

---

## ✨ Features

**Gameplay**
- Real-time multiplayer: friends join from any browser through a shareable **private room link**
- **AI bots** fill the arena automatically, so a match is always running even when you play alone
- 5 power-ups: health, shield, rapid fire, triple shot and speed boost
- Dash ability, spawn protection, kill streaks (*DOUBLE KILL → RAMPAGE → GODLIKE*)
- Timed rounds (first to 15 kills or 3 minutes), then a results screen and an automatic restart
- Live leaderboard, kill feed, minimap, Tab scoreboard, ping display

**Engineering**
- **Authoritative server**: the client sends only key presses, and Python decides everything
  else. A modified client can't teleport, speed-hack or give itself health.
- Fixed-timestep **30 Hz game loop** using `asyncio`. Each room runs its own loop, which stops when the room is empty.
- **Snapshot interpolation** on the client for smooth movement despite network jitter
- Collision detection: circle-vs-rectangle resolution, Liang–Barsky line clipping for
  line of sight, sub-stepped bullets so they can't pass through walls
- **Bot AI** state machine: hunt, keep fighting distance, circle-strafe, lead shots,
  retreat to health packs, avoid walls
- **Secure by design**: every client message is validated and clamped, names are
  sanitised, there are per-connection rate limits, message size caps, a join timeout,
  room and player caps, a strict Content-Security-Policy, XSS-safe DOM updates and a non-root Docker container
- **29 automated tests (95% coverage)**, Ruff linting, GitHub Actions CI on Python 3.10–3.12

## 🎮 Controls

| Key | Action |
|---|---|
| <kbd>W</kbd> <kbd>A</kbd> <kbd>S</kbd> <kbd>D</kbd> | Move |
| <kbd>↑</kbd> <kbd>←</kbd> <kbd>↓</kbd> <kbd>→</kbd> | Shoot (hold two for diagonals) |
| <kbd>Space</kbd> | Shoot where you're facing |
| <kbd>Shift</kbd> | Dash |
| <kbd>Tab</kbd> | Scoreboard |
| <kbd>M</kbd> / <kbd>H</kbd> / <kbd>Esc</kbd> | Mute / Help / Leave |

## 🏗️ Architecture

```
   Browser (each player)                         Python server (FastAPI + asyncio)
 ┌──────────────────────────┐   key presses    ┌──────────────────────────────────────┐
 │ game.js                  │ ───────────────▶ │ main.py      WebSocket endpoint      │
 │  • reads keyboard        │   (WebSocket)    │ protocol.py  validates every message │
 │  • interpolates snapshots│                  │ rooms.py     one 30 Hz loop per room │
 │  • draws canvas + HUD    │ ◀─────────────── │ game.py      physics, combat, rounds │
 │  • particles + sound     │  world snapshot  │ bots.py      AI opponents            │
 └──────────────────────────┘   30× a second   │ physics.py   collision maths         │
                                               └──────────────────────────────────────┘
```

Every tick (1/30 s) the server:
1. reads each player's latest input (bots generate theirs with AI)
2. moves players, resolves wall collisions, fires bullets
3. moves bullets and applies hits, kills and power-up pickups
4. checks whether the round is over
5. sends one compact JSON snapshot to everyone in the room

## 🚀 Run it locally

```bash
git clone https://github.com/InsightRobin/neon-arena.git
cd neon-arena
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn arena.main:app --reload
```

Open **http://127.0.0.1:8000**. To test multiplayer, open a second browser window and join the same room.

Friends on the **same Wi-Fi** can join with
`uvicorn arena.main:app --host 0.0.0.0` and `http://<your-local-IP>:8000`.

### Docker
```bash
docker build -t neon-arena .
docker run -p 8000:8000 neon-arena
```

## ☁️ Deploy free on Render

1. Push this repo to GitHub.
2. On [render.com](https://render.com), click **New → Blueprint** and select the repo. It reads `render.yaml` automatically.
3. Wait for the status to show **Live**, then share your `https://<name>.onrender.com` link.

The free plan sleeps after a period with no visitors, so the first visit afterwards takes about a minute to wake it.

## 🧪 Development

```bash
pip install -r requirements-dev.txt
pytest --cov=arena     # 29 tests
ruff check .           # lint
```

Game balance (speeds, damage, round length, bot count...) is all in [`arena/config.py`](arena/config.py).

## 🗂️ Project structure

```
neon-arena/
├── arena/
│   ├── main.py        # FastAPI app, HTTP routes, WebSocket endpoint
│   ├── rooms.py       # room manager + async fixed-timestep game loop
│   ├── game.py        # the simulation: movement, combat, power-ups, rounds
│   ├── bots.py        # AI opponents
│   ├── physics.py     # vector maths and collision detection
│   ├── world.py       # arena layout and spawn points
│   ├── entities.py    # Player / Bullet / PowerUp data classes
│   ├── protocol.py    # input validation and sanitising
│   └── config.py      # all tunable game settings
├── static/            # browser client: index.html, style.css, game.js
├── tests/             # pytest suite
├── LEARNING_GUIDE.md  # how every part works, plus interview questions
├── Dockerfile
└── render.yaml
```

## 🛣️ Roadmap

- Client-side prediction and server reconciliation for even snappier controls
- Persistent global leaderboard (PostgreSQL)
- More maps and weapon types
- Spatial hashing for collision checks to support larger rooms

## 📄 License

MIT © 2026 Robin Miah
