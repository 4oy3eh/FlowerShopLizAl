"""Unit tests for the slot-aware stop ordering heuristic."""

import itertools

from services.route_optimizer import chunk_points, optimize, respects_slots, tour_cost


def _line_matrix(positions: list[float]) -> list[list[float]]:
    """Travel time = distance between points on a line (node 0 = depot)."""
    return [[abs(a - b) for b in positions] for a in positions]


def test_visits_every_stop_exactly_once():
    matrix = _line_matrix([0, 5, 1, 9, 3])
    tour = optimize(matrix, {1: None, 2: None, 3: None, 4: None})
    assert sorted(tour) == [1, 2, 3, 4]


def test_unconstrained_tour_is_optimal_on_small_input():
    positions = [0, 7, 2, 9, 4, 1]
    matrix = _line_matrix(positions)
    stops = list(range(1, len(positions)))
    best = min(tour_cost(matrix, list(p)) for p in itertools.permutations(stops))
    tour = optimize(matrix, {n: None for n in stops})
    assert tour_cost(matrix, tour) == best


def test_time_slots_are_never_violated():
    # Far stop promised early, near stop promised late: order must follow slots
    matrix = _line_matrix([0, 10, 1, 2])
    slots = {1: 0, 2: 1, 3: None}
    tour = optimize(matrix, slots)
    assert respects_slots(tour, slots)
    assert tour.index(1) < tour.index(2)


def test_flexible_stop_is_inserted_on_the_way():
    # Depot 0 → slot stop at 10; flexible stop at 5 lies on the way
    matrix = _line_matrix([0, 10, 5])
    tour = optimize(matrix, {1: 0, 2: None})
    assert tour_cost(matrix, tour) == 20


def test_chunk_points_overlap_by_one():
    points = [f'p{i}' for i in range(16)]  # depot + 15 stops
    chunks = chunk_points(points, size=9)
    assert chunks[0] == points[:9]
    assert chunks[1][0] == chunks[0][-1]
    assert chunks[-1][-1] == points[-1]
    assert all(len(c) <= 9 for c in chunks)


def test_chunk_points_short_route_is_single_link():
    assert chunk_points(['base', 'a', 'b']) == [['base', 'a', 'b']]
    assert chunk_points(['base']) == []
