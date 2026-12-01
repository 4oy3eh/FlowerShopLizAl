"""Courier trips: creation, stop ordering, navigation links and status cascade.

Public API:
    :func:`create_route`       — build a trip from dispatcher-selected orders.
    :func:`optimize_route`     — (re)compute the visiting order.
    :func:`move_stop`          — manual ↑/↓ correction by the dispatcher.
    :func:`remove_from_route`  — take an order off its trip (edits, cancels).
    :func:`start_route`        — courier left: route + orders → in progress.
    :func:`complete_if_done`   — close the trip after the last stop.
    :func:`maps_links`, :func:`navigate_url` — Google Maps URLs.

All public functions raise :class:`ValueError` with a user-readable message
on any rule violation.
"""

from urllib.parse import quote

from config import GEO_CITY, TIME_SLOTS
from services import geo_service
from services.route_optimizer import chunk_points, optimize

MAPS_DIR = 'https://www.google.com/maps/dir/'


# ---------------------------------------------------------------------------
# Points and links
# ---------------------------------------------------------------------------

def stop_point(lat: float | None, lng: float | None, address: str | None) -> str:
    """Return the string Google Maps should navigate to for one stop.

    Coordinates are preferred: they are exact even when the street was
    renamed or the address is written informally.
    """
    if lat is not None and lng is not None:
        return f'{lat:.6f},{lng:.6f}'
    return f'{address or ""}, {GEO_CITY}'.strip(', ')


def navigate_url(lat: float | None, lng: float | None, address: str | None) -> str:
    """Turn-by-turn navigation from the courier's current location to a stop."""
    target = quote(stop_point(lat, lng, address), safe='')
    return f'https://www.google.com/maps/dir/?api=1&destination={target}&travelmode=driving'


def _base(db) -> tuple[str, tuple[float, float] | None]:
    """Return the shop address and its cached coordinates (geocoded once)."""
    rows = dict(db.execute(
        "SELECT key, value FROM system_settings WHERE key IN ('base_address', 'base_geo')"
    ).fetchall())
    address = (rows.get('base_address') or GEO_CITY).strip()
    cached = rows.get('base_geo') or ''
    if cached.endswith('|' + address):
        lat, lng = cached.split('|', 1)[0].split(',')
        return address, (float(lat), float(lng))
    point = geo_service.geocode(address)
    if point:
        db.execute(
            "INSERT OR REPLACE INTO system_settings (key, value) VALUES ('base_geo', ?)",
            (f'{point[0]},{point[1]}|{address}',),
        )
        db.commit()
    return address, point


def maps_links(db, route_id: int) -> list[str]:
    """Overview links for the whole trip, split into ≤9-point legs.

    Args:
        db: Active SQLite connection.
        route_id: Primary key of the route.

    Returns:
        One or more Google Maps directions URLs; each next link starts at
        the last stop of the previous one.
    """
    address, point = _base(db)
    origin = stop_point(point[0], point[1], None) if point else address
    stops = db.execute(
        """SELECT lat, lng, delivery_address FROM orders
            WHERE route_id = ? AND order_status != 'delivered'
            ORDER BY route_order""",
        (route_id,),
    ).fetchall()
    points = [origin] + [stop_point(s['lat'], s['lng'], s['delivery_address']) for s in stops]
    return [MAPS_DIR + '/'.join(quote(p, safe='') for p in leg) for leg in chunk_points(points)]


# ---------------------------------------------------------------------------
# Creating and ordering a trip
# ---------------------------------------------------------------------------

def _ensure_coords(db, orders: list) -> None:
    """Geocode orders that have an address but no coordinates yet."""
    for order in orders:
        if order['lat'] is None and order['delivery_address']:
            point = geo_service.geocode(order['delivery_address'])
            if point:
                db.execute('UPDATE orders SET lat = ?, lng = ? WHERE id = ?',
                           (point[0], point[1], order['id']))
    db.commit()


def _slot_rank(desired_time: str | None) -> int | None:
    """Rank of a promised slot (``None`` = any time)."""
    return TIME_SLOTS.index(desired_time) if desired_time in TIME_SLOTS else None


def optimize_route(db, route_id: int) -> dict:
    """Recompute the visiting order of a trip and store it in ``route_order``.

    Stops that could not be geocoded keep their relative order at the end so
    the dispatcher can place them manually.

    Args:
        db: Active SQLite connection.
        route_id: Primary key of the route.

    Returns:
        ``{'source': 'osrm'|'straight-line'|'none', 'unresolved': int}``.
    """
    query = """SELECT id, lat, lng, delivery_address, desired_time FROM orders
                WHERE route_id = ? ORDER BY route_order, id"""
    _ensure_coords(db, db.execute(query, (route_id,)).fetchall())
    orders = db.execute(query, (route_id,)).fetchall()
    located = [o for o in orders if o['lat'] is not None]
    unresolved = [o for o in orders if o['lat'] is None]

    _, base_point = _base(db)
    source = 'none'
    ordered = located
    if located:
        depot = base_point or (located[0]['lat'], located[0]['lng'])
        matrix, source = geo_service.travel_matrix(
            [depot] + [(o['lat'], o['lng']) for o in located])
        slots = {i: _slot_rank(o['desired_time']) for i, o in enumerate(located, start=1)}
        ordered = [located[node - 1] for node in optimize(matrix, slots)]

    for position, order in enumerate(ordered + unresolved, start=1):
        db.execute('UPDATE orders SET route_order = ? WHERE id = ?', (position, order['id']))
    db.commit()
    return {'source': source, 'unresolved': len(unresolved)}


def _validate_selection(db, order_ids: list[int], max_orders: int) -> list:
    """Load selected orders and check they can go on a new trip."""
    if not order_ids:
        raise ValueError('Отметьте хотя бы один заказ')
    if len(order_ids) > max_orders:
        raise ValueError(f'Слишком много заказов: максимум {max_orders} за одну ходку')
    marks = ','.join('?' * len(order_ids))
    orders = db.execute(
        f"""SELECT id, delivery_date FROM orders
             WHERE id IN ({marks}) AND order_status = 'ready'
               AND is_pickup = 0 AND route_id IS NULL""",
        order_ids,
    ).fetchall()
    if len(orders) != len(set(order_ids)):
        raise ValueError('Часть заказов уже в маршруте или ещё не собрана — обновите страницу')
    if len({o['delivery_date'] for o in orders}) > 1:
        raise ValueError('В одном маршруте могут быть заказы только на одну дату')
    return orders


def create_route(db, order_ids: list[int], max_orders: int = 15) -> int:
    """Create a courier trip from selected ready orders and optimise it.

    Args:
        db: Active SQLite connection.
        order_ids: Orders chosen by the dispatcher (ready, delivery, unrouted).
        max_orders: Car capacity (``system_settings.max_bouquets_per_route``).

    Returns:
        Primary key of the new ``delivery_routes`` row.

    Raises:
        ValueError: On an empty/oversized selection or ineligible orders.
    """
    orders = _validate_selection(db, order_ids, max_orders)
    delivery_date = orders[0]['delivery_date']
    route_number = db.execute(
        'SELECT COUNT(*) FROM delivery_routes WHERE delivery_date = ?', (delivery_date,)
    ).fetchone()[0] + 1
    try:
        cursor = db.execute(
            """INSERT INTO delivery_routes
                   (route_number, status, total_orders, delivery_date)
               VALUES (?, 'planning', ?, ?)""",
            (route_number, len(orders), delivery_date),
        )
        route_id = cursor.lastrowid
        for position, order in enumerate(orders, start=1):
            db.execute(
                """UPDATE orders SET route_id = ?, route_order = ?,
                          updated_at = datetime('now') WHERE id = ?""",
                (route_id, position, order['id']),
            )
        db.commit()
    except Exception:
        db.rollback()
        raise
    optimize_route(db, route_id)
    return route_id


# ---------------------------------------------------------------------------
# Manual corrections
# ---------------------------------------------------------------------------

def _renumber(db, route_id: int) -> None:
    """Close gaps in ``route_order`` and refresh ``total_orders``."""
    ids = [r['id'] for r in db.execute(
        'SELECT id FROM orders WHERE route_id = ? ORDER BY route_order, id', (route_id,)
    ).fetchall()]
    for position, order_id in enumerate(ids, start=1):
        db.execute('UPDATE orders SET route_order = ? WHERE id = ?', (position, order_id))
    db.execute('UPDATE delivery_routes SET total_orders = ? WHERE id = ?', (len(ids), route_id))


def move_stop(db, route_id: int, order_id: int, direction: int) -> None:
    """Swap a stop with its neighbour (``direction`` = -1 up, +1 down).

    Args:
        db: Active SQLite connection.
        route_id: Primary key of the route.
        order_id: Stop to move.
        direction: ``-1`` to move earlier, ``+1`` to move later.
    """
    _renumber(db, route_id)
    ids = [r['id'] for r in db.execute(
        'SELECT id FROM orders WHERE route_id = ? ORDER BY route_order', (route_id,)
    ).fetchall()]
    if order_id not in ids:
        raise ValueError('Заказ не в этом маршруте')
    pos = ids.index(order_id)
    other = pos + direction
    if 0 <= other < len(ids):
        ids[pos], ids[other] = ids[other], ids[pos]
        for position, oid in enumerate(ids, start=1):
            db.execute('UPDATE orders SET route_order = ? WHERE id = ?', (position, oid))
    db.commit()


def remove_from_route(db, order_id: int, commit: bool = True) -> None:
    """Take an order off its trip and renumber the remaining stops.

    A ``delivering`` order goes back to ``ready``.  No-op when the order is
    not on a route.

    Args:
        db: Active SQLite connection.
        order_id: Order to remove.
        commit: Commit immediately (``False`` inside a caller's transaction).
    """
    row = db.execute('SELECT route_id FROM orders WHERE id = ?', (order_id,)).fetchone()
    if row is None or row['route_id'] is None:
        return
    db.execute(
        """UPDATE orders
              SET route_id = NULL, route_order = NULL,
                  order_status = CASE WHEN order_status = 'delivering'
                                      THEN 'ready' ELSE order_status END,
                  updated_at = datetime('now')
            WHERE id = ?""",
        (order_id,),
    )
    _renumber(db, row['route_id'])
    if commit:
        db.commit()


# ---------------------------------------------------------------------------
# Status cascade — no per-order clicking
# ---------------------------------------------------------------------------

def start_route(db, route_id: int) -> None:
    """Mark the trip as started; every ready stop becomes ``delivering``.

    Idempotent: called by the dispatcher button and by the courier's first tap.
    """
    db.execute(
        """UPDATE delivery_routes
              SET status = 'in_progress',
                  actual_start = COALESCE(actual_start, datetime('now'))
            WHERE id = ? AND status IN ('planning', 'loading')""",
        (route_id,),
    )
    db.execute(
        """UPDATE orders SET order_status = 'delivering', updated_at = datetime('now')
            WHERE route_id = ? AND order_status = 'ready'""",
        (route_id,),
    )
    db.commit()


def complete_if_done(db, route_id: int) -> bool:
    """Close the trip when no stop is left to deliver.

    Returns:
        ``True`` if the route is (now) completed.
    """
    left = db.execute(
        """SELECT COUNT(*) FROM orders
            WHERE route_id = ? AND order_status IN ('ready', 'delivering')""",
        (route_id,),
    ).fetchone()[0]
    if left:
        return False
    db.execute(
        """UPDATE delivery_routes
              SET status = 'completed', actual_end = COALESCE(actual_end, datetime('now'))
            WHERE id = ?""",
        (route_id,),
    )
    db.commit()
    return True
