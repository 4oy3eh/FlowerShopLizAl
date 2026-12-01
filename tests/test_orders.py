"""Order lifecycle, editing and stock rules."""

import pytest

from services.order_service import (
    cancel_order,
    mark_assembled,
    unmark_assembled,
    update_order,
)
from services.route_service import create_route


def _order(db, order_id):
    return db.execute('SELECT * FROM orders WHERE id = ?', (order_id,)).fetchone()


def _edit_payload(db, order_id, **overrides):
    """Form-like payload reproducing an order, with field overrides."""
    o = _order(db, order_id)
    items = db.execute('SELECT variety_id, quantity FROM order_items WHERE order_id = ?',
                       (order_id,)).fetchall()
    data = {
        'customer_phone': '', 'recipient_name': o['recipient_name'],
        'recipient_phone': o['recipient_phone'], 'is_pickup': str(o['is_pickup']),
        'delivery_address': o['delivery_address'], 'delivery_lat': '', 'delivery_lng': '',
        'delivery_date': o['delivery_date'], 'desired_time': o['desired_time'] or '',
        'bouquets': [{
            'variety_ids': [str(i['variety_id']) for i in items],
            'quantities': [str(i['quantity']) for i in items],
            'ribbon_color_id': str(o['ribbon_color_id']), 'tissue': 'none',
        }],
    }
    data.update(overrides)
    return data


def test_one_tap_assembly_and_undo(db, make_order):
    order_id = make_order()
    mark_assembled(db, order_id)
    assert _order(db, order_id)['order_status'] == 'ready'
    with pytest.raises(ValueError):
        mark_assembled(db, order_id)
    unmark_assembled(db, order_id)
    assert _order(db, order_id)['order_status'] == 'new'


def test_edit_keeps_original_flower_price(db, make_order):
    order_id = make_order(qty=5)
    old_unit = db.execute('SELECT unit_price FROM order_items WHERE order_id = ?',
                          (order_id,)).fetchone()[0]
    db.execute('UPDATE tulip_varieties SET current_sell_price = current_sell_price * 2')
    db.commit()

    update_order(db, order_id, _edit_payload(db, order_id))

    item = db.execute('SELECT unit_price, line_total FROM order_items WHERE order_id = ?',
                      (order_id,)).fetchone()
    assert item['unit_price'] == old_unit
    assert item['line_total'] == old_unit * 5
    assert _order(db, order_id)['flowers_total'] == old_unit * 5


def test_edit_address_takes_order_off_route(db, make_order):
    first, second = make_order(), make_order()
    for oid in (first, second):
        mark_assembled(db, oid)
    route_id = create_route(db, [first, second])

    update_order(db, first, _edit_payload(db, first, delivery_address='Соборна вулиця, 7'))

    edited = _order(db, first)
    assert edited['route_id'] is None and edited['lat'] is None
    remaining = db.execute('SELECT route_order FROM orders WHERE route_id = ?', (route_id,)).fetchall()
    assert [r[0] for r in remaining] == [1]
    assert db.execute('SELECT total_orders FROM delivery_routes WHERE id = ?',
                      (route_id,)).fetchone()[0] == 1


def test_edit_without_address_change_keeps_route_and_coords(db, make_order):
    order_id = make_order()
    mark_assembled(db, order_id)
    create_route(db, [order_id])
    update_order(db, order_id, _edit_payload(db, order_id))
    edited = _order(db, order_id)
    assert edited['route_id'] is not None and edited['lat'] is not None


def test_recipients_page_does_not_flip_pickup(client, db, make_order):
    order_id = make_order(pickup=True)
    client.post(f'/orders/{order_id}/recipient',
                data={'recipient_name': 'Новое имя', 'recipient_phone': '+380501234567'})
    order = _order(db, order_id)
    assert order['is_pickup'] == 1 and order['delivery_price'] == 0
    assert order['recipient_name'] == 'Новое имя'


def test_done_orders_stay_out_of_stock(app, db, make_order):
    from routes.inventory import _reserved_qty
    order_id = make_order(qty=7)
    variety_id = db.execute('SELECT variety_id FROM order_items WHERE order_id = ?',
                            (order_id,)).fetchone()[0]
    db.execute("UPDATE orders SET order_status = 'done' WHERE id = ?", (order_id,))
    db.commit()
    assert _reserved_qty(variety_id) == 7


def test_cancel_returns_stock(db, make_order):
    order_id = make_order(qty=3)
    variety_id = db.execute('SELECT variety_id FROM order_items WHERE order_id = ?',
                            (order_id,)).fetchone()[0]
    before = db.execute('SELECT stock_available FROM tulip_varieties WHERE id = ?',
                        (variety_id,)).fetchone()[0]
    cancel_order(db, order_id)
    after = db.execute('SELECT stock_available FROM tulip_varieties WHERE id = ?',
                       (variety_id,)).fetchone()[0]
    assert after == before + 3
