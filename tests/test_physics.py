import pytest

from arena.physics import (
    Rect,
    circle_rect_overlap,
    circles_overlap,
    has_line_of_sight,
    normalise,
    push_circle_out_of_rect,
    segment_intersects_rect,
)

BOX = Rect(100, 100, 100, 100)


def test_normalise():
    assert normalise(3, 4) == pytest.approx((0.6, 0.8))
    assert normalise(0, 0) == (0.0, 0.0)


def test_circles_overlap():
    assert circles_overlap(0, 0, 10, 15, 0, 10)
    assert not circles_overlap(0, 0, 10, 25, 0, 10)


def test_circle_rect_overlap():
    assert circle_rect_overlap(95, 150, 10, BOX)
    assert not circle_rect_overlap(80, 150, 10, BOX)


def test_push_out_from_side():
    x, y = push_circle_out_of_rect(95, 150, 10, BOX)
    assert x == pytest.approx(90) and y == pytest.approx(150)
    assert not circle_rect_overlap(x, y, 10, BOX)


def test_push_out_when_centre_inside():
    x, y = push_circle_out_of_rect(105, 150, 10, BOX)   # nearest edge is the left one
    assert x == pytest.approx(90)


def test_no_push_when_clear():
    assert push_circle_out_of_rect(50, 50, 10, BOX) == (50, 50)


def test_segment_intersection_and_line_of_sight():
    assert segment_intersects_rect(0, 150, 300, 150, BOX)
    assert not segment_intersects_rect(0, 50, 300, 50, BOX)
    assert not has_line_of_sight(0, 150, 300, 150, [BOX])
    assert has_line_of_sight(0, 50, 300, 50, [BOX])
