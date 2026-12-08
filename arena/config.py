"""Game balance and server settings - tweak these to change how the game feels."""

# --- Server ---------------------------------------------------------------
TICK_RATE = 30                 # simulation steps per second (server authoritative)
MAX_HUMANS_PER_ROOM = 12
MAX_ROOMS = 50
MIN_PLAYERS = 6                # bots fill the room up to this many players
MAX_MESSAGES_PER_SECOND = 60   # per connection - anything above is treated as abuse
MAX_MESSAGE_BYTES = 1024
JOIN_TIMEOUT_SECONDS = 10

# --- Arena ----------------------------------------------------------------
ARENA_WIDTH = 2400
ARENA_HEIGHT = 1600

# --- Players --------------------------------------------------------------
PLAYER_RADIUS = 22
PLAYER_SPEED = 270             # pixels per second
SPEED_BOOST = 1.45
MAX_HP = 100
RESPAWN_SECONDS = 3.0
SPAWN_PROTECTION_SECONDS = 2.0
DASH_SPEED = 820
DASH_SECONDS = 0.16
DASH_COOLDOWN_SECONDS = 2.0

# --- Weapons --------------------------------------------------------------
BULLET_SPEED = 720
BULLET_RADIUS = 6
BULLET_LIFETIME = 1.2
BULLET_DAMAGE = 20
FIRE_COOLDOWN = 0.22
RAPID_FIRE_COOLDOWN = 0.09
TRIPLE_SHOT_SPREAD = 0.18      # radians

# --- Power-ups ------------------------------------------------------------
POWERUP_RADIUS = 18
POWERUP_SPAWN_SECONDS = 6.0
MAX_POWERUPS = 6
HEALTH_PACK_HP = 40
SHIELD_HP = 60
EFFECT_SECONDS = {"rapid": 8.0, "triple": 8.0, "speed": 6.0, "shield": 12.0}
POWERUP_KINDS = ["health", "shield", "rapid", "triple", "speed"]
DEATH_DROP_CHANCE = 0.4

# --- Rounds ---------------------------------------------------------------
KILLS_TO_WIN = 15
ROUND_SECONDS = 180
INTERMISSION_SECONDS = 8

# --- Cosmetics ------------------------------------------------------------
COLORS = ["#00f0ff", "#ff2bd6", "#39ff14", "#ffe600", "#ff6b00", "#9d4dff", "#ff3355", "#ffffff"]
BOT_NAMES = [
    "Ph4ntom", "ByteBandit", "NullPtr", "Glitch", "R00tkit", "Cipher",
    "Zer0Day", "Packet", "Trojan", "Spectre", "Botnet", "Kernel",
]
