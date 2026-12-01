"""Batch assembly board: what to assemble for a day and which pile it goes to.

Real-world feedback: stepping every order through several statuses one by
one was too slow.  The board shows all orders for a delivery date grouped
into *piles* (one per time slot, plus "any time" and "pickup"), a pick list
of total stems per variety, and a single "Собран ✓" action per order.
"""

from config import TIME_SLOTS
from services.order_service import ASSEMBLE_FROM

TISSUE_LABELS = {
    'florist': 'любая',
    'none':    'без тишью',
    'white':   'белая',
    'cream':   'молочная',
    'black':   'чёрная',
    'pink':    'розовая',
}

PILE_ANYTIME = 'anytime'
PILE_PICKUP = 'pickup'

_ORDERS_SQL = """
    SELECT o.id, o.order_number, o.order_status, o.is_pickup, o.desired_time,
           o.recipient_name, o.delivery_address, o.route_id,
           o.wrapping_id, o.ribbon_color_id, o.tissue, o.has_note, o.note_text,
           w.name AS wrapping_name, r.name AS ribbon_name,
           dr.route_number
      FROM orders o
      LEFT JOIN wrapping_options w ON o.wrapping_id     = w.id
      LEFT JOIN ribbon_colors    r ON o.ribbon_color_id = r.id
      LEFT JOIN delivery_routes dr ON o.route_id        = dr.id
"""


def pile_for(is_pickup: bool, desired_time: str | None) -> tuple[str, str]:
    """Return the ``(key, label)`` of the pile an assembled bouquet goes to.

    Args:
        is_pickup: Whether the customer collects the order.
        desired_time: Delivery slot such as ``'10:00-12:00'`` or ``None``.

    Returns:
        Tuple of a stable pile key and a human-readable Russian label.
    """
    if is_pickup:
        return PILE_PICKUP, 'Самовывоз'
    if desired_time:
        return desired_time, desired_time.replace('-', '–')
    return PILE_ANYTIME, 'Любое время · позвонить'


def _pile_sort_key(key: str) -> int:
    """Order piles chronologically; "any time" and "pickup" go last."""
    if key in TIME_SLOTS:
        return TIME_SLOTS.index(key)
    return len(TIME_SLOTS) + (0 if key == PILE_ANYTIME else 1)


def short_number(order_number: str) -> str:
    """Turn ``'2027-0012'`` into ``'12'`` — easy to write on a ribbon tag."""
    tail = order_number.rsplit('-', 1)[-1]
    return tail.lstrip('0') or '0'


def _load_bouquets(db, order_ids: list[int]) -> dict[int, list[dict]]:
    """Load bouquets with their flower items for many orders in two queries.

    Args:
        db: Active SQLite connection.
        order_ids: Orders to load bouquets for.

    Returns:
        Mapping ``order_id → [bouquet dict with 'items' list]``.
    """
    if not order_ids:
        return {}
    marks = ','.join('?' * len(order_ids))
    bouquets = db.execute(
        f"""SELECT ob.id, ob.order_id, ob.position, ob.tissue, ob.has_note,
                   ob.note_text, wo.name AS wrapping_name, rc.name AS ribbon_name
              FROM order_bouquets ob
              LEFT JOIN wrapping_options wo ON ob.wrapping_id     = wo.id
              LEFT JOIN ribbon_colors    rc ON ob.ribbon_color_id = rc.id
             WHERE ob.order_id IN ({marks})
             ORDER BY ob.order_id, ob.position""",
        order_ids,
    ).fetchall()
    items = db.execute(
        f"""SELECT oi.order_id, oi.bouquet_id, oi.quantity, tv.name AS variety_name
              FROM order_items oi
              JOIN tulip_varieties tv ON oi.variety_id = tv.id
             WHERE oi.order_id IN ({marks})
             ORDER BY oi.id""",
        order_ids,
    ).fetchall()

    by_bouquet: dict[int | None, list] = {}
    for item in items:
        by_bouquet.setdefault(item['bouquet_id'] or -item['order_id'], []).append(item)

    result: dict[int, list[dict]] = {}
    for b in bouquets:
        entry = dict(b)
        entry['items'] = by_bouquet.get(b['id'], [])
        result.setdefault(b['order_id'], []).append(entry)
    # Legacy orders (no order_bouquets rows) keep items with bouquet_id NULL
    for order_id in order_ids:
        if order_id not in result and -order_id in by_bouquet:
            result[order_id] = [{'items': by_bouquet[-order_id], 'legacy': True}]
    return result


def _with_legacy_fields(order: dict, bouquets: list[dict]) -> list[dict]:
    """Fill wrapping/ribbon/note on a legacy bouquet from the order row."""
    for b in bouquets:
        if b.get('legacy'):
            for key in ('wrapping_name', 'ribbon_name', 'tissue', 'has_note', 'note_text'):
                b[key] = order[key]
    return bouquets


def build_card(order: dict, bouquets: list[dict]) -> dict:
    """Assemble the view-model for one order card on the board.

    Args:
        order: Row from :data:`_ORDERS_SQL` converted to ``dict``.
        bouquets: Bouquets of this order (see :func:`_load_bouquets`).

    Returns:
        Dict with order fields plus ``bouquets``, ``pile_key``, ``pile_label``,
        ``short_number``, ``is_assembled`` and ``stems``.
    """
    pile_key, pile_label = pile_for(bool(order['is_pickup']), order['desired_time'])
    card = dict(order)
    card['bouquets'] = _with_legacy_fields(order, bouquets)
    card['pile_key'] = pile_key
    card['pile_label'] = pile_label
    card['short_number'] = short_number(order['order_number'])
    card['is_assembled'] = order['order_status'] not in ASSEMBLE_FROM
    card['stems'] = sum(i['quantity'] for b in bouquets for i in b['items'])
    return card


def load_card(db, order_id: int) -> dict | None:
    """Load a single board card (used by HTMX swaps after a tap).

    Args:
        db: Active SQLite connection.
        order_id: Primary key of the order.

    Returns:
        Card dict as produced by :func:`build_card`, or ``None``.
    """
    row = db.execute(_ORDERS_SQL + ' WHERE o.id = ?', (order_id,)).fetchone()
    if row is None:
        return None
    return build_card(dict(row), _load_bouquets(db, [order_id]).get(order_id, []))


def pick_list(cards: list[dict]) -> list[tuple[str, int]]:
    """Sum stems per variety across cards that still need assembling.

    Args:
        cards: Board cards.

    Returns:
        ``[(variety_name, total_qty), …]`` sorted by quantity, largest first.
    """
    totals: dict[str, int] = {}
    for card in cards:
        if card['is_assembled']:
            continue
        for bouquet in card['bouquets']:
            for item in bouquet['items']:
                name = item['variety_name']
                totals[name] = totals.get(name, 0) + item['quantity']
    return sorted(totals.items(), key=lambda pair: (-pair[1], pair[0]))


def load_board(db, delivery_date: str) -> dict:
    """Build the full assembly board for one delivery date.

    Args:
        db: Active SQLite connection.
        delivery_date: ISO date, e.g. ``'2027-03-08'``.

    Returns:
        Dict with ``piles`` (list of ``{key, label, cards, todo}``),
        ``pick_list``, ``todo_count`` and ``done_count``.
    """
    rows = db.execute(
        _ORDERS_SQL + " WHERE o.delivery_date = ? AND o.order_status != 'cancelled'"
                      ' ORDER BY o.id',
        (delivery_date,),
    ).fetchall()
    orders = [dict(r) for r in rows]
    bouquets = _load_bouquets(db, [o['id'] for o in orders])
    cards = [build_card(o, bouquets.get(o['id'], [])) for o in orders]

    piles: dict[str, dict] = {}
    for card in cards:
        pile = piles.setdefault(card['pile_key'], {
            'key': card['pile_key'], 'label': card['pile_label'], 'cards': [], 'todo': 0,
        })
        pile['cards'].append(card)
        pile['todo'] += 0 if card['is_assembled'] else 1
    for pile in piles.values():
        # Unassembled first, so the florist always sees work at the top
        pile['cards'].sort(key=lambda c: (c['is_assembled'], c['id']))

    todo = sum(1 for c in cards if not c['is_assembled'])
    return {
        'piles': sorted(piles.values(), key=lambda p: _pile_sort_key(p['key'])),
        'pick_list': pick_list(cards),
        'todo_count': todo,
        'done_count': len(cards) - todo,
    }
