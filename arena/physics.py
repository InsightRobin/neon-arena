"""2D geometry helpers: vectors, circle/rectangle collisions and line of sight."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float

    def to_list(self) -> list[float]:
        return [self.x, self.y, self.w, self.h]


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def length(x: float, y: float) -> float:
    return math.hypot(x, y)


def normalise(x: float, y: float) -> tuple[float, float]:
    """Return a unit vector (or (0, 0) for a zero vector)."""
    n = math.hypot(x, y)
    return (x / n, y / n) if n > 1e-9 else (0.0, 0.0)


def distance(ax: float, ay: float, bx: float, by: float) -> float:
    return math.hypot(ax - bx, ay - by)


def circles_overlap(ax: float, ay: float, ar: float, bx: float, by: float, br: float) -> bool:
    return (ax - bx) ** 2 + (ay - by) ** 2 <= (ar + br) ** 2


def circle_rect_overlap(cx: float, cy: float, r: float, rect: Rect) -> bool:
    nx = clamp(cx, rect.x, rect.x + rect.w)
    ny = clamp(cy, rect.y, rect.y + rect.h)
    return (cx - nx) ** 2 + (cy - ny) ** 2 < r * r


def push_circle_out_of_rect(cx: float, cy: float, r: float, rect: Rect) -> tuple[float, float]:
    """If the circle overlaps the rectangle, return a corrected centre position.

    Uses the closest point on the rectangle; when the centre is inside the
    rectangle it is pushed out along the axis of least penetration.
    """
    nx = clamp(cx, rect.x, rect.x + rect.w)
    ny = clamp(cy, rect.y, rect.y + rect.h)
    dx, dy = cx - nx, cy - ny
    dist_sq = dx * dx + dy * dy
    if dist_sq >= r * r:
        return cx, cy
    if dist_sq > 1e-9:
        dist = math.sqrt(dist_sq)
        push = r - dist
        return cx + dx / dist * push, cy + dy / dist * push
    # Centre inside the rectangle: move out through the nearest edge.
    left = cx - rect.x
    right = rect.x + rect.w - cx
    top = cy - rect.y
    bottom = rect.y + rect.h - cy
    smallest = min(left, right, top, bottom)
    if smallest == left:
        return rect.x - r, cy
    if smallest == right:
        return rect.x + rect.w + r, cy
    if smallest == top:
        return cx, rect.y - r
    return cx, rect.y + rect.h + r


def segment_intersects_rect(x1: float, y1: float, x2: float, y2: float, rect: Rect) -> bool:
    """Liang-Barsky line clipping: does the segment pass through the rectangle?"""
    dx, dy = x2 - x1, y2 - y1
    t0, t1 = 0.0, 1.0
    for p, q in (
        (-dx, x1 - rect.x),
        (dx, rect.x + rect.w - x1),
        (-dy, y1 - rect.y),
        (dy, rect.y + rect.h - y1),
    ):
        if abs(p) < 1e-12:
            if q < 0:
                return False
            continue
        t = q / p
        if p < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return False
    return True


def has_line_of_sight(x1: float, y1: float, x2: float, y2: float, walls: list[Rect]) -> bool:
    return not any(segment_intersects_rect(x1, y1, x2, y2, w) for w in walls)
