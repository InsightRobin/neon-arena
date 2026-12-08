/* NEON ARENA - browser client
 *
 * The client is deliberately "dumb": it sends which keys are held and draws
 * whatever the Python server says is happening. All game rules live on the
 * server, so a modified client can't cheat.
 *
 * Sections:
 *   1. Lobby           4. Interpolation (smooth movement)
 *   2. Networking      5. Rendering (canvas)
 *   3. Input           6. HUD, effects and sound
 */
"use strict";

const COLORS = ["#00f0ff", "#ff2bd6", "#39ff14", "#ffe600", "#ff6b00", "#9d4dff", "#ff3355", "#ffffff"];
const POWERUP_STYLE = {
  health: { color: "#39ff14", label: "+" },
  shield: { color: "#00f0ff", label: "S" },
  rapid:  { color: "#ffe600", label: "R" },
  triple: { color: "#ff2bd6", label: "3" },
  speed:  { color: "#ff6b00", label: "»" },
};
const EFFECT_NAMES = { rapid: "RAPID FIRE", triple: "TRIPLE SHOT", speed: "SPEED", shield: "SHIELD" };
const INTERP_DELAY = 0.08;   // seconds: render slightly in the past so we can interpolate
const VIEW_WIDTH = 1350;     // how many world pixels fit across the screen

const $ = (id) => document.getElementById(id);
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* storage unavailable */ } },
};

/* ======================================================================
 * 1. LOBBY
 * ==================================================================== */
let chosenColor = store.get("na_color") || COLORS[0];
$("name").value = store.get("na_name") || "";

for (const c of COLORS) {
  const sw = document.createElement("button");
  sw.type = "button";
  sw.className = "swatch";
  sw.style.setProperty("--c", c);
  sw.setAttribute("role", "radio");
  sw.setAttribute("aria-label", c);
  sw.setAttribute("aria-checked", String(c === chosenColor));
  sw.addEventListener("click", () => {
    chosenColor = c;
    document.querySelectorAll(".swatch").forEach((s) => s.setAttribute("aria-checked", String(s === sw)));
  });
  $("swatches").append(sw);
}

const urlRoom = new URLSearchParams(location.search).get("room");
if (urlRoom) {
  $("room-code").value = urlRoom.toUpperCase();
  $("lobby-msg").textContent = `You've been invited to room ${urlRoom.toUpperCase()}. Press JOIN.`;
}

function lobbyMessage(text) { $("lobby-msg").textContent = text; }

async function refreshOnline() {
  try {
    const res = await fetch("/api/rooms");
    const { rooms } = await res.json();
    const humans = rooms.reduce((n, r) => n + r.humans, 0);
    $("online").textContent = `● ${humans} player${humans === 1 ? "" : "s"} online · ${rooms.length} room${rooms.length === 1 ? "" : "s"}`;
  } catch { $("online").textContent = ""; }
}
refreshOnline();
setInterval(() => { if (!socket) refreshOnline(); }, 5000);

$("play-public").addEventListener("click", () => startGame("PUBLIC"));
$("join-room").addEventListener("click", () => {
  const code = $("room-code").value.trim().toUpperCase();
  if (!/^[A-Z0-9]{3,8}$/.test(code)) return lobbyMessage("Room codes are 3-8 letters/numbers.");
  startGame(code);
});
$("room-code").addEventListener("keydown", (e) => { if (e.key === "Enter") $("join-room").click(); });
$("name").addEventListener("keydown", (e) => { if (e.key === "Enter") $("play-public").click(); });
$("create-room").addEventListener("click", async () => {
  $("create-room").disabled = true;
  try {
    const res = await fetch("/api/rooms", { method: "POST" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Could not create room");
    startGame(data.code);
  } catch (err) {
    lobbyMessage(err.message);
  } finally {
    $("create-room").disabled = false;
  }
});

/* ======================================================================
 * 2. NETWORKING
 * ==================================================================== */
let socket = null;
let myId = null;
let roomCode = null;
let mapInfo = null;
let snapshots = [];          // recent server states, oldest first
let serverOffset = null;     // estimate of (server time - local time)
let latest = null;           // newest snapshot
let rtt = null;

function startGame(code) {
  if (socket) return;                     // already connecting
  const name = $("name").value.trim() || "Player";
  store.set("na_name", name);
  store.set("na_color", chosenColor);
  audio.unlock();
  lobbyMessage("Connecting...");

  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/${encodeURIComponent(code)}`);
  socket = ws;

  ws.addEventListener("open", () => {
    ws.send(JSON.stringify({ type: "join", name, color: chosenColor }));
  });
  ws.addEventListener("message", (ev) => { if (ws === socket) handleMessage(JSON.parse(ev.data)); });
  ws.addEventListener("close", (ev) => {
    if (ws !== socket) return;            // we left on purpose (Esc)
    const wasPlaying = myId !== null;
    leaveGame();
    lobbyMessage(ev.reason || (wasPlaying ? "Disconnected from server." : "Could not connect."));
  });
}

function handleMessage(msg) {
  switch (msg.type) {
    case "welcome":
      myId = msg.id;
      roomCode = msg.room;
      mapInfo = msg.map;
      buildMapLayer();
      enterGameScreen();
      break;
    case "state":
      onSnapshot(msg);
      break;
    case "pong":
      rtt = performance.now() - msg.t;
      $("ping").textContent = `${Math.round(rtt)} ms`;
      break;
    case "error":
      lobbyMessage(msg.message);
      break;
  }
}

function onSnapshot(snap) {
  const localNow = performance.now() / 1000;
  const offset = snap.t - localNow;
  // Smooth the clock offset so network jitter doesn't make things stutter.
  serverOffset = serverOffset === null ? offset : serverOffset * 0.9 + offset * 0.1;
  if (Math.abs(offset - serverOffset) > 0.5) serverOffset = offset;   // big jump (e.g. tab was hidden)

  snapshots.push(snap);
  while (snapshots.length > 30) snapshots.shift();
  latest = snap;
  for (const e of snap.events) handleEvent(e);
}

function send(obj) {
  if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(obj));
}

setInterval(() => send({ type: "ping", t: performance.now() }), 2000);

function enterGameScreen() {
  $("lobby").classList.add("hidden");
  $("game").classList.remove("hidden");
  $("room-label").textContent = roomCode;
  if (roomCode !== "PUBLIC") history.replaceState(null, "", `?room=${roomCode}`);
  lobbyMessage("");
  showHelp(6000);
  resize();
}

function leaveGame() {
  const old = socket;
  socket = null;
  if (old) { try { old.close(); } catch { /* ignore */ } }
  myId = null; latest = null; snapshots = []; serverOffset = null;
  particles.length = 0;
  $("game").classList.add("hidden");
  $("lobby").classList.remove("hidden");
  $("killfeed").replaceChildren();
  refreshOnline();
}

$("copy-link").addEventListener("click", async () => {
  const link = `${location.origin}/?room=${roomCode}`;
  try { await navigator.clipboard.writeText(link); flash("INVITE LINK COPIED"); }
  catch { prompt("Copy this invite link:", link); }
});

/* ======================================================================
 * 3. INPUT (keyboard only)
 * ==================================================================== */
const keys = new Set();
let lastSentInput = "";
let lastSentAt = 0;

const GAME_KEYS = new Set(["KeyW", "KeyA", "KeyS", "KeyD", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
  "Space", "ShiftLeft", "ShiftRight", "Tab"]);

window.addEventListener("keydown", (e) => {
  if (myId === null) return;                       // in lobby: let inputs type normally
  if (GAME_KEYS.has(e.code)) e.preventDefault();   // stop arrows/space scrolling the page
  if (e.repeat) return;
  keys.add(e.code);
  if (e.code === "KeyM") toggleMute();
  if (e.code === "KeyH") showHelp($("help").classList.contains("fade") ? 5000 : 0);
  if (e.code === "Escape") leaveGame();
});
window.addEventListener("keyup", (e) => keys.delete(e.code));
window.addEventListener("blur", () => keys.clear());

function currentInput() {
  let sx = (keys.has("ArrowRight") ? 1 : 0) - (keys.has("ArrowLeft") ? 1 : 0);
  let sy = (keys.has("ArrowDown") ? 1 : 0) - (keys.has("ArrowUp") ? 1 : 0);
  if (!sx && !sy && keys.has("Space")) {
    const me = latest && latest.players.find((p) => p.id === myId);
    if (me) { sx = +Math.cos(me.a).toFixed(3); sy = +Math.sin(me.a).toFixed(3); }
  }
  return {
    type: "input",
    u: keys.has("KeyW"), d: keys.has("KeyS"), l: keys.has("KeyA"), r: keys.has("KeyD"),
    sx, sy,
    dash: keys.has("ShiftLeft") || keys.has("ShiftRight"),
  };
}

// Send input when it changes, plus a heartbeat - well under the server's rate limit.
setInterval(() => {
  if (myId === null) return;
  const inp = currentInput();
  const json = JSON.stringify(inp);
  const now = performance.now();
  if (json !== lastSentInput || now - lastSentAt > 250) {
    send(inp);
    lastSentInput = json;
    lastSentAt = now;
  }
}, 33);

/* ======================================================================
 * 4. INTERPOLATION
 * Server snapshots arrive ~30 times a second. Drawing them directly would
 * look jerky, so we draw the world slightly in the past and blend between
 * the two snapshots either side of that moment.
 * ==================================================================== */
const lerp = (a, b, t) => a + (b - a) * t;
function lerpAngle(a, b, t) {
  let d = b - a;
  while (d > Math.PI) d -= 2 * Math.PI;
  while (d < -Math.PI) d += 2 * Math.PI;
  return a + d * t;
}

function interpolatedPlayers() {
  if (!snapshots.length) return [];
  const renderTime = performance.now() / 1000 + serverOffset - INTERP_DELAY;
  let older = snapshots[0], newer = snapshots[snapshots.length - 1];
  for (let i = snapshots.length - 1; i > 0; i--) {
    if (snapshots[i - 1].t <= renderTime) { older = snapshots[i - 1]; newer = snapshots[i]; break; }
  }
  const span = newer.t - older.t;
  const t = span > 0 ? Math.min(1, Math.max(0, (renderTime - older.t) / span)) : 1;
  const previous = new Map(older.players.map((p) => [p.id, p]));
  return newer.players.map((p) => {
    const q = previous.get(p.id);
    // Don't blend across a respawn (that would draw a streak across the map).
    if (!q || !q.alive || !p.alive || Math.hypot(p.x - q.x, p.y - q.y) > 200) return p;
    return { ...p, x: lerp(q.x, p.x, t), y: lerp(q.y, p.y, t), a: lerpAngle(q.a, p.a, t) };
  });
}

/* ======================================================================
 * 5. RENDERING
 * ==================================================================== */
const canvas = $("canvas");
const ctx = canvas.getContext("2d");
const mini = $("minimap");
const mctx = mini.getContext("2d");
let mapLayer = null;          // pre-rendered static map (walls, grid) for speed
let dpr = 1, cssW = 0, cssH = 0;
let camX = 0, camY = 0, shake = 0;

function resize() {
  dpr = Math.min(window.devicePixelRatio || 1, 2);
  cssW = window.innerWidth; cssH = window.innerHeight;
  canvas.width = Math.round(cssW * dpr);
  canvas.height = Math.round(cssH * dpr);
}
window.addEventListener("resize", resize);

function buildMapLayer() {
  const { width, height, walls } = mapInfo;
  mapLayer = document.createElement("canvas");
  mapLayer.width = width; mapLayer.height = height;
  const g = mapLayer.getContext("2d");
  g.fillStyle = "#070a18";
  g.fillRect(0, 0, width, height);
  g.strokeStyle = "rgba(0,240,255,0.07)";
  g.lineWidth = 1;
  for (let x = 0; x <= width; x += 80) { g.beginPath(); g.moveTo(x, 0); g.lineTo(x, height); g.stroke(); }
  for (let y = 0; y <= height; y += 80) { g.beginPath(); g.moveTo(0, y); g.lineTo(width, y); g.stroke(); }
  g.shadowColor = "#ff2bd6"; g.shadowBlur = 30; g.strokeStyle = "#ff2bd6"; g.lineWidth = 6;
  g.strokeRect(3, 3, width - 6, height - 6);
  for (const [x, y, w, h] of walls) {
    g.shadowColor = "#00f0ff"; g.shadowBlur = 22;
    g.fillStyle = "rgba(0, 240, 255, 0.10)";
    g.fillRect(x, y, w, h);
    g.strokeStyle = "#00f0ff"; g.lineWidth = 3;
    g.strokeRect(x + 1.5, y + 1.5, w - 3, h - 3);
  }
  g.shadowBlur = 0;
}

function glowDot(x, y, r, color, alpha = 1) {
  ctx.globalAlpha = alpha * 0.25;
  ctx.fillStyle = color;
  ctx.beginPath(); ctx.arc(x, y, r * 2.4, 0, Math.PI * 2); ctx.fill();
  ctx.globalAlpha = alpha;
  ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill();
  ctx.globalAlpha = 1;
}

function drawPlayer(p, isMe, time) {
  const r = mapInfo.player_radius;
  ctx.save();
  ctx.translate(p.x, p.y);

  ctx.globalAlpha = 0.18;                                   // outer glow
  ctx.fillStyle = p.c;
  ctx.beginPath(); ctx.arc(0, 0, r * 1.9, 0, Math.PI * 2); ctx.fill();
  ctx.globalAlpha = 1;

  ctx.rotate(p.a);                                          // gun barrel
  ctx.fillStyle = p.c;
  ctx.fillRect(r - 4, -5, 18, 10);
  ctx.rotate(-p.a);

  ctx.fillStyle = "#0a0d1f";                                // body
  ctx.strokeStyle = p.c; ctx.lineWidth = 4;
  ctx.beginPath(); ctx.arc(0, 0, r, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
  ctx.fillStyle = p.c;
  ctx.beginPath(); ctx.arc(0, 0, r * 0.38, 0, Math.PI * 2); ctx.fill();

  if (p.sh > 0) {                                           // shield bubble
    ctx.strokeStyle = "rgba(0,240,255,0.8)"; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.arc(0, 0, r + 9 + Math.sin(time * 6) * 1.5, 0, Math.PI * 2); ctx.stroke();
  }
  if (p.prot) {                                             // spawn protection
    ctx.setLineDash([6, 6]); ctx.lineDashOffset = -time * 30;
    ctx.strokeStyle = "rgba(255,255,255,0.85)"; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(0, 0, r + 6, 0, Math.PI * 2); ctx.stroke();
    ctx.setLineDash([]);
  }
  if (isMe) {
    ctx.strokeStyle = "rgba(255,230,0,0.5)"; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(0, 0, r + 15, -0.6 + time, 0.6 + time); ctx.stroke();
    ctx.beginPath(); ctx.arc(0, 0, r + 15, Math.PI - 0.6 + time, Math.PI + 0.6 + time); ctx.stroke();
  }

  // Name and health bar
  ctx.font = "bold 13px Consolas, monospace";
  ctx.textAlign = "center";
  ctx.fillStyle = isMe ? "#ffe600" : "#e6f7ff";
  ctx.fillText(p.n + (p.bot ? " •bot" : ""), 0, -r - 20);
  const bw = 46, frac = Math.max(0, p.hp) / mapInfo.max_hp;
  ctx.fillStyle = "rgba(255,255,255,0.12)";
  ctx.fillRect(-bw / 2, -r - 14, bw, 5);
  ctx.fillStyle = frac > 0.35 ? "#39ff14" : "#ff3355";
  ctx.fillRect(-bw / 2, -r - 14, bw * frac, 5);
  if (p.sh > 0) { ctx.fillStyle = "#00f0ff"; ctx.fillRect(-bw / 2, -r - 9, bw * Math.min(1, p.sh / 60), 2); }
  ctx.restore();
}

function drawPowerup(u, time) {
  const style = POWERUP_STYLE[u.k];
  const pulse = 1 + Math.sin(time * 4 + u.id) * 0.12;
  const r = mapInfo.powerup_radius * pulse;
  glowDot(u.x, u.y, r, style.color, 0.9);
  ctx.fillStyle = "#05060f";
  ctx.font = "bold 18px Consolas, monospace";
  ctx.textAlign = "center"; ctx.textBaseline = "middle";
  ctx.fillText(style.label, u.x, u.y + 1);
  ctx.textBaseline = "alphabetic";
}

function render(time, dt) {
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.fillStyle = "#05060f";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  if (!latest || !mapInfo) return;

  const players = interpolatedPlayers();
  const me = players.find((p) => p.id === myId);

  // Camera follows you (or the arena centre while you're dead), with easing.
  const zoom = Math.max(0.55, Math.min(1.25, cssW / VIEW_WIDTH));
  const target = me && me.alive ? me : { x: camX || mapInfo.width / 2, y: camY || mapInfo.height / 2 };
  camX += (target.x - camX) * Math.min(1, dt * 10);
  camY += (target.y - camY) * Math.min(1, dt * 10);
  // Keep the camera inside the arena so you never stare at empty space.
  const halfW = cssW / zoom / 2, halfH = cssH / zoom / 2, pad = 40;
  camX = halfW * 2 >= mapInfo.width + pad * 2 ? mapInfo.width / 2
    : Math.max(halfW - pad, Math.min(mapInfo.width - halfW + pad, camX));
  camY = halfH * 2 >= mapInfo.height + pad * 2 ? mapInfo.height / 2
    : Math.max(halfH - pad, Math.min(mapInfo.height - halfH + pad, camY));
  shake = Math.max(0, shake - dt * 30);
  const sx = (Math.random() - 0.5) * shake, sy = (Math.random() - 0.5) * shake;

  ctx.setTransform(dpr * zoom, 0, 0, dpr * zoom,
    dpr * (cssW / 2 - camX * zoom + sx), dpr * (cssH / 2 - camY * zoom + sy));

  ctx.drawImage(mapLayer, 0, 0);
  for (const u of latest.powerups) drawPowerup(u, time);
  for (const [x, y, c] of latest.bullets) glowDot(x, y, mapInfo.bullet_radius, c);

  ctx.globalCompositeOperation = "lighter";
  updateAndDrawParticles(dt);
  ctx.globalCompositeOperation = "source-over";

  for (const p of players) if (p.alive && p.id !== myId) drawPlayer(p, false, time);
  if (me && me.alive) drawPlayer(me, true, time);

  drawMinimap(players);
}

function drawMinimap(players) {
  const w = mini.width, h = mini.height;
  const kx = w / mapInfo.width, ky = h / mapInfo.height;
  mctx.clearRect(0, 0, w, h);
  mctx.fillStyle = "rgba(0,240,255,0.25)";
  for (const [x, y, ww, hh] of mapInfo.walls) mctx.fillRect(x * kx, y * ky, ww * kx, hh * ky);
  for (const u of latest.powerups) {
    mctx.fillStyle = POWERUP_STYLE[u.k].color;
    mctx.fillRect(u.x * kx - 2, u.y * ky - 2, 4, 4);
  }
  for (const p of players) {
    if (!p.alive) continue;
    const me = p.id === myId;
    mctx.fillStyle = me ? "#ffe600" : p.c;
    mctx.beginPath(); mctx.arc(p.x * kx, p.y * ky, me ? 4.5 : 3, 0, Math.PI * 2); mctx.fill();
  }
}

/* ======================================================================
 * 6. HUD, EFFECTS AND SOUND
 * ==================================================================== */
const particles = [];

function burst(x, y, color, count, speed, life, size) {
  for (let i = 0; i < count; i++) {
    const a = Math.random() * Math.PI * 2, s = speed * (0.3 + Math.random() * 0.7);
    particles.push({ x, y, vx: Math.cos(a) * s, vy: Math.sin(a) * s, life, max: life, color, size: size * (0.5 + Math.random()) });
  }
  if (particles.length > 900) particles.splice(0, particles.length - 900);
}

function updateAndDrawParticles(dt) {
  for (let i = particles.length - 1; i >= 0; i--) {
    const p = particles[i];
    p.life -= dt;
    if (p.life <= 0) { particles.splice(i, 1); continue; }
    p.x += p.vx * dt; p.y += p.vy * dt;
    p.vx *= 0.92; p.vy *= 0.92;
    ctx.globalAlpha = p.life / p.max;
    ctx.fillStyle = p.color;
    ctx.fillRect(p.x - p.size / 2, p.y - p.size / 2, p.size, p.size);
  }
  ctx.globalAlpha = 1;
}

function nearMe(x, y, range = 700) {
  const me = latest && latest.players.find((p) => p.id === myId);
  return me && Math.hypot(me.x - x, me.y - y) < range;
}

function handleEvent(e) {
  switch (e.t) {
    case "shot":
      if (e.id === myId) audio.shoot();
      break;
    case "spark":
      burst(e.x, e.y, e.c, 5, 160, 0.25, 4);
      break;
    case "hit":
      burst(e.x, e.y, e.c, 10, 260, 0.35, 5);
      if (e.id === myId) { shake = Math.max(shake, 10); audio.hurt(); }
      else if (nearMe(e.x, e.y)) audio.hit();
      break;
    case "dash":
      burst(e.x, e.y, e.c, 14, 120, 0.4, 6);
      break;
    case "pickup":
      burst(e.x, e.y, POWERUP_STYLE[e.kind].color, 18, 220, 0.5, 5);
      if (e.id === myId) { audio.pickup(); flash(e.kind === "health" ? "+40 HP" : EFFECT_NAMES[e.kind]); }
      break;
    case "kill": {
      burst(e.x, e.y, e.c, 50, 420, 0.9, 7);
      burst(e.x, e.y, "#ffffff", 20, 300, 0.5, 4);
      if (nearMe(e.x, e.y, 900)) { shake = Math.max(shake, 7); audio.explode(); }
      addKillfeed(e);
      if (e.kid === myId && e.announce) announce(e.announce);
      else if (e.kid === myId) audio.kill();
      break;
    }
    case "round_over":
      audio.roundOver();
      break;
    case "round_start":
      announce("FIGHT!");
      break;
  }
}

function addKillfeed(e) {
  const li = document.createElement("li");
  if (e.kid === myId || e.vid === myId) li.classList.add("me");
  const k = document.createElement("span");
  k.textContent = e.killer || "???"; k.style.color = e.kc || "#fff";
  const x = document.createElement("span"); x.className = "x"; x.textContent = "✖";
  const v = document.createElement("span");
  v.textContent = e.victim; v.style.color = e.c;
  li.append(k, x, v);
  $("killfeed").prepend(li);
  while ($("killfeed").children.length > 6) $("killfeed").lastChild.remove();
  setTimeout(() => { li.style.opacity = "0"; setTimeout(() => li.remove(), 600); }, 5000);
}

function announce(text) {
  const el = $("announce");
  el.textContent = text;
  el.classList.remove("show"); void el.offsetWidth; el.classList.add("show");
  audio.announce();
}

function flash(text) {
  const el = $("announce");
  el.textContent = text;
  el.classList.remove("show"); void el.offsetWidth; el.classList.add("show");
}

let helpTimer = null;
function showHelp(ms) {
  clearTimeout(helpTimer);
  $("help").classList.toggle("fade", ms === 0);
  if (ms > 0) helpTimer = setTimeout(() => $("help").classList.add("fade"), ms);
}

function scoreRows(players, table, limit) {
  table.replaceChildren();
  const head = table.insertRow();
  for (const h of ["#", "PLAYER", "KILLS", "DEATHS", "BEST STREAK"]) {
    const th = document.createElement("th"); th.textContent = h; head.append(th);
  }
  players.slice(0, limit).forEach((p, i) => {
    const tr = table.insertRow();
    if (p.id === myId) tr.className = "me";
    for (const v of [i + 1, p.n + (p.bot ? " (bot)" : ""), p.k, p.d, p.bs]) tr.insertCell().textContent = v;
  });
}

function sortedPlayers() {
  return [...latest.players].sort((a, b) => b.k - a.k || a.d - b.d);
}

function updateHud() {
  if (!latest) return;
  const me = latest.players.find((p) => p.id === myId);
  const ranked = sortedPlayers();

  // Leaderboard
  const lb = $("leaderboard");
  lb.replaceChildren();
  const h = document.createElement("h4"); h.textContent = "LEADERBOARD"; lb.append(h);
  ranked.forEach((p, i) => {
    if (i >= 6 && p.id !== myId) return;
    const row = document.createElement("div");
    row.className = "lb-row" + (p.id === myId ? " me" : "");
    const rank = document.createElement("span"); rank.className = "rank"; rank.textContent = i + 1;
    const dot = document.createElement("span"); dot.className = "dot"; dot.style.setProperty("--c", p.c);
    const nm = document.createElement("span"); nm.className = "nm"; nm.textContent = p.n;
    row.append(rank, dot, nm);
    if (p.bot) { const b = document.createElement("span"); b.className = "bot"; b.textContent = "BOT"; row.append(b); }
    const kd = document.createElement("span"); kd.className = "kd"; kd.textContent = `${p.k} / ${p.d}`;
    row.append(kd);
    lb.append(row);
  });

  // Round timer
  const r = latest.round;
  const mins = Math.floor(r.remaining / 60), secs = String(r.remaining % 60).padStart(2, "0");
  $("timer").textContent = r.state === "playing" ? `${mins}:${secs}` : "--:--";
  $("timer").classList.toggle("low", r.state === "playing" && r.remaining <= 20);
  $("goal").textContent = `FIRST TO ${r.kills_to_win}`;

  // Intermission
  $("intermission").classList.toggle("hidden", r.state !== "intermission");
  if (r.state === "intermission") {
    $("winner-text").textContent = r.winner ? `${r.winner} WINS!` : "ROUND OVER";
    scoreRows(ranked, $("final-table"), 8);
    $("next-round").textContent = `Next round in ${r.remaining}s`;
  }

  // Scoreboard (hold Tab)
  $("scoreboard").classList.toggle("hidden", !keys.has("Tab") || r.state === "intermission");
  if (keys.has("Tab")) scoreRows(ranked, $("score-table"), 12);

  if (!me) return;
  // Health, shield, dash, effects
  const hpFrac = Math.max(0, me.hp) / mapInfo.max_hp;
  $("hp-fill").style.width = `${hpFrac * 100}%`;
  $("hp-fill").classList.toggle("low", hpFrac <= 0.35);
  $("shield-fill").style.width = `${Math.min(1, me.sh / 60) * 100}%`;
  $("hp-text").textContent = me.sh > 0 ? `${me.hp} +${me.sh}` : `${me.hp}`;
  $("dash").classList.toggle("ready", me.dash <= 0);
  $("dash").textContent = me.dash <= 0 ? "DASH READY" : `DASH ${me.dash.toFixed(1)}s`;
  const fx = $("effects");
  fx.replaceChildren();
  for (const [k, left] of Object.entries(me.fx)) {
    const chip = document.createElement("span");
    chip.className = "effect";
    chip.style.setProperty("--c", POWERUP_STYLE[k].color);
    chip.textContent = `${EFFECT_NAMES[k]} ${Math.ceil(left)}s`;
    fx.append(chip);
  }

  // Respawn overlay
  $("respawn").classList.toggle("hidden", me.alive || r.state === "intermission");
  if (!me.alive) $("respawn-text").textContent = `Respawning in ${Math.ceil(me.rsp)}...`;
}
setInterval(updateHud, 100);

/* ---- Sound: tiny synthesised effects with the Web Audio API (no files) ---- */
const audio = (() => {
  let ac = null, muted = store.get("na_muted") === "1";
  function tone(freq, dur, type = "square", vol = 0.05, slide = 0) {
    if (!ac || muted) return;
    const t = ac.currentTime;
    const osc = ac.createOscillator(), gain = ac.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, t);
    if (slide) osc.frequency.exponentialRampToValueAtTime(Math.max(30, freq + slide), t + dur);
    gain.gain.setValueAtTime(vol, t);
    gain.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    osc.connect(gain).connect(ac.destination);
    osc.start(t); osc.stop(t + dur);
  }
  return {
    unlock() { try { ac = ac || new AudioContext(); ac.resume(); } catch { ac = null; } },
    get muted() { return muted; },
    set muted(v) { muted = v; store.set("na_muted", v ? "1" : "0"); },
    shoot() { tone(880, 0.06, "square", 0.025, -500); },
    hit() { tone(300, 0.05, "triangle", 0.03); },
    hurt() { tone(160, 0.15, "sawtooth", 0.06, -80); },
    kill() { tone(520, 0.08, "square", 0.05); setTimeout(() => tone(780, 0.12, "square", 0.05), 70); },
    explode() { tone(120, 0.35, "sawtooth", 0.06, -90); },
    pickup() { tone(660, 0.08, "sine", 0.06); setTimeout(() => tone(990, 0.1, "sine", 0.06), 60); },
    announce() { [523, 659, 784].forEach((f, i) => setTimeout(() => tone(f, 0.12, "square", 0.05), i * 80)); },
    roundOver() { [784, 659, 523, 392].forEach((f, i) => setTimeout(() => tone(f, 0.18, "triangle", 0.06), i * 140)); },
  };
})();

function toggleMute() {
  audio.muted = !audio.muted;
  $("mute").textContent = audio.muted ? "🔇" : "🔊";
}
$("mute").addEventListener("click", toggleMute);
$("mute").textContent = audio.muted ? "🔇" : "🔊";

/* ---- Main loop ---- */
let lastFrame = performance.now();
function frame(now) {
  const dt = Math.min(0.05, (now - lastFrame) / 1000);
  lastFrame = now;
  render(now / 1000, dt);
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
