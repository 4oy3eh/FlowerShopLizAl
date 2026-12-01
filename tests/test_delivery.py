"""Trip creation, courier checklist and automatic status cascade."""

import pytest

from services.order_service import mark_assembled
from services.route_service import create_route, maps_links


def _ready(make_order, db, **kwargs):
    order_id = make_order(**kwargs)
    mark_assembled(db, order_id)
    return order_id


def _status(db, order_id):
    return db.execute('SELECT order_status, payment_status FROM orders WHERE id = ?',
                      (order_id,)).fetchone()


def test_route_respects_slots_and_includes_anytime(db, make_order):
    late = _ready(make_order, db, slot='14:00-16:00', lat=45.336, lng=28.83)
    early = _ready(make_order, db, slot='10:00-12:00', lat=45.36, lng=28.85)
    anytime = _ready(make_order, db, slot='', lat=45.35, lng=28.84)
    route_id = create_route(db, [late, early, anytime])

    order = [r[0] for r in db.execute(
        'SELECT id FROM orders WHERE route_id = ? ORDER BY route_order', (route_id,))]
    assert set(order) == {late, early, anytime}
    assert order.index(early) < order.index(late)


def test_route_rejects_unassembled_and_oversized(db, make_order):
    not_ready = make_order()
    with pytest.raises(ValueError):
        create_route(db, [not_ready])
    ids = [_ready(make_order, db) for _ in range(3)]
    with pytest.raises(ValueError):
        create_route(db, ids, max_orders=2)


def test_unresolved_address_goes_last(db, make_order):
    located = _ready(make_order, db)
    unknown = _ready(make_order, db, address='невідома вулиця 1', lat=None, lng=None)
    route_id = create_route(db, [unknown, located])
    order = [r[0] for r in db.execute(
        'SELECT id FROM orders WHERE route_id = ? ORDER BY route_order', (route_id,))]
    assert order == [located, unknown]


def test_long_route_gets_several_map_links(db, make_order):
    ids = [_ready(make_order, db, lat=45.34 + i * 0.001, lng=28.83) for i in range(12)]
    route_id = create_route(db, ids)
    assert len(maps_links(db, route_id)) == 2


def test_courier_delivery_records_payment_and_closes_route(client, db, make_order):
    first, second = _ready(make_order, db), _ready(make_order, db)
    route_id = create_route(db, [first, second])
    balance = db.execute('SELECT total_price - paid_amount FROM orders WHERE id = ?',
                         (first,)).fetchone()[0]

    client.post(f'/courier/{route_id}/stop/{first}/delivered',
                data={'amount': str(balance), 'payment_type': 'cash'})

    assert tuple(_status(db, first)) == ('delivered', 'paid')
    assert _status(db, second)['order_status'] == 'delivering'  # cascade on first tap
    assert db.execute("SELECT COUNT(*) FROM payment_log WHERE order_id = ? AND received_by = 'курьер'",
                      (first,)).fetchone()[0] == 1

    client.post(f'/courier/{route_id}/stop/{second}/delivered', data={'amount': '0'})
    assert db.execute('SELECT status FROM delivery_routes WHERE id = ?',
                      (route_id,)).fetchone()[0] == 'completed'


def test_courier_cannot_touch_foreign_stop(client, db, make_order):
    in_route, other = _ready(make_order, db), _ready(make_order, db)
    route_id = create_route(db, [in_route])
    client.post(f'/courier/{route_id}/stop/{other}/delivered')
    assert _status(db, other)['order_status'] == 'ready'
