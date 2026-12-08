"""The arena map: walls and spawn points.

The layout is mirrored left/right and top/bottom so no spawn has an
unfair advantage.
"""

from __future__ import annotations

import random

from . import config
from .physics import Rect, circle_rect_overlap

W, H = config.ARENA_WIDTH, config.ARENA_HEIGHT


def _mirror(rects: list[Rect]) -> list[Rect]:
    """Mirror one quadrant's walls into all four quadrants (deduplicated)."""
    out: list[Rect] = []
    for r in rects:
        for mx in (False, True):
            for my in (False, True):
                x = W - r.x - r.w if mx else r.x
                y = H - r.y - r.h if my else r.y
                candidate = Rect(x, y, r.w, r.h)
                if candidate not in out:
                    out.append(candidate)
    return out


def build_walls() -> list[Rect]:
    quadrant = [
        Rect(300, 250, 260, 40),     # top-left L shape
        Rect(300, 250, 40, 220),
        Rect(760, 180, 40, 260),     # vertical pillar
        Rect(520, 620, 200, 40),     # mid-left bar
        Rect(1000, 420, 120, 120),   # inner block
    ]
    walls = _mirror(quadrant)
    walls.append(Rect(W / 2 - 90, H / 2 - 90, 180, 180))  # centre block
    return walls


WALLS = build_walls()

SPAWN_POINTS = [
    (120, 120), (W - 120, 120), (120, H - 120), (W - 120, H - 120),
    (W / 2, 140), (W / 2, H - 140), (140, H / 2), (W - 140, H / 2),
    (620, 420), (W - 620, 420), (620, H - 420), (W - 620, H - 420),
]


def is_free(x: float, y: float, radius: float) -> bool:
    if not (radius <= x <= W - radius and radius <= y <= H - radius):
        return False
    return not any(circle_rect_overlap(x, y, radius, w) for w in WALLS)


def random_free_point(rng: random.Random, radius: float, margin: float = 60) -> tuple[float, float]:
    for _ in range(200):
        x = rng.uniform(margin, W - margin)
        y = rng.uniform(margin, H - margin)
        if is_free(x, y, radius + 10):
            return x, y
    return W / 4, H / 4
