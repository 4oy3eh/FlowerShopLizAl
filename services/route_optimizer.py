"""Stop ordering for a courier trip — a small, time-slot-aware TSP heuristic.

Pure functions only (no DB, no network) so they are fully unit-testable.

Problem: visit N addresses starting and ending at the shop, minimising
driving time, **without breaking promised time slots**: a stop promised for
10:00–12:00 must come before any stop promised for 12:00–14:00.  Stops with
no slot ("any time, call first") may go anywhere.

Algorithm (N ≤ ~20 per trip, so simple heuristics are near-optimal):

1. Timed stops, slot by slot, are chained with *nearest neighbour*.
2. Flexible stops are added with *cheapest insertion* anywhere in the tour.
3. A *2-opt* pass reverses segments while the tour gets shorter and slot
   order stays valid.
"""

Matrix = list[list[float]]

DEPOT = 0


def tour_cost(matrix: Matrix, tour: list[int]) -> float:
    """Total round-trip time of ``DEPOT → tour… → DEPOT``.

    Args:
        matrix: Travel-time matrix; node 0 is the depot.
        tour: Stop node indices in visiting order (depot excluded).

    Returns:
        Sum of leg durations.
    """
    path = [DEPOT, *tour, DEPOT]
    return sum(matrix[a][b] for a, b in zip(path, path[1:]))


def respects_slots(tour: list[int], slots: dict[int, int | None]) -> bool:
    """Check that timed stops appear in non-decreasing slot order.

    Args:
        tour: Stop node indices in visiting order.
        slots: ``node → slot rank`` (``None`` = any time).

    Returns:
        ``True`` if no later slot is visited before an earlier one.
    """
    last = -1
    for node in tour:
        rank = slots.get(node)
        if rank is None:
            continue
        if rank < last:
            return False
        last = rank
    return True


def _nearest_neighbour_chain(matrix: Matrix, slots: dict[int, int | None]) -> list[int]:
    """Chain timed stops slot by slot, always driving to the closest next one."""
    tour: list[int] = []
    current = DEPOT
    for rank in sorted({r for r in slots.values() if r is not None}):
        remaining = [n for n, r in slots.items() if r == rank]
        while remaining:
            nearest = min(remaining, key=lambda n: matrix[current][n])
            tour.append(nearest)
            remaining.remove(nearest)
            current = nearest
    return tour


def _cheapest_insertion(matrix: Matrix, tour: list[int], nodes: list[int]) -> list[int]:
    """Insert each flexible node where it adds the least extra driving time."""
    tour = list(tour)
    for node in nodes:
        path = [DEPOT, *tour, DEPOT]
        best_pos, best_delta = 0, float('inf')
        for pos in range(len(path) - 1):
            a, b = path[pos], path[pos + 1]
            delta = matrix[a][node] + matrix[node][b] - matrix[a][b]
            if delta < best_delta:
                best_pos, best_delta = pos, delta
        tour.insert(best_pos, node)
    return tour


def _two_opt(matrix: Matrix, tour: list[int], slots: dict[int, int | None]) -> list[int]:
    """Reverse segments while it shortens the tour and keeps slots valid."""
    best, best_cost = list(tour), tour_cost(matrix, tour)
    improved = True
    while improved:
        improved = False
        for i in range(len(best) - 1):
            for j in range(i + 1, len(best)):
                candidate = best[:i] + best[i:j + 1][::-1] + best[j + 1:]
                cost = tour_cost(matrix, candidate)
                if cost < best_cost - 1e-9 and respects_slots(candidate, slots):
                    best, best_cost, improved = candidate, cost, True
    return best


def optimize(matrix: Matrix, slots: dict[int, int | None]) -> list[int]:
    """Compute a good visiting order for all stops.

    Args:
        matrix: Square travel-time matrix; node 0 is the depot (shop),
            nodes ``1..N`` are stops.
        slots: ``node → slot rank`` for every stop node; ``None`` means the
            stop has no promised time window.

    Returns:
        Stop node indices (depot excluded) in visiting order.
    """
    tour = _nearest_neighbour_chain(matrix, slots)
    flexible = [n for n, r in slots.items() if r is None]
    tour = _cheapest_insertion(matrix, tour, flexible)
    return _two_opt(matrix, tour, slots)


def chunk_points(points: list[str], size: int = 9) -> list[list[str]]:
    """Split a long list of route points into overlapping navigation legs.

    Google Maps handles only ~10 points per link, so a 15-stop trip becomes
    two links; each next link starts from the last point of the previous one.

    Args:
        points: Origin followed by stops, as Maps-compatible strings.
        size: Maximum points per link (origin included).

    Returns:
        List of point lists, consecutive lists sharing one boundary point.
    """
    if len(points) <= size:
        return [points] if len(points) >= 2 else []
    chunks, start = [], 0
    while start < len(points) - 1:
        chunks.append(points[start:start + size])
        start += size - 1
    return chunks
