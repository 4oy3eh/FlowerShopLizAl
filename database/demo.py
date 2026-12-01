"""Demo data for local exploration and README screenshots.

Creates ~18 realistic orders for 8 March on real Izmail streets (fictional
recipients and phone numbers).  Coordinates are embedded so the demo works
offline; one address is left without coordinates on purpose to show the
"not found on the map" flow.

Usage::

    DATABASE_PATH=data/demo.db python -m database.demo

Refuses to run against a database that already contains orders.
"""

import sqlite3

from services.order_service import create_order, mark_assembled
from services.payment_service import record_payment

DEMO_DATE = '2027-03-08'
BASE_ADDRESS = 'Ізмаїл, проспект Незалежності, 10'
BASE_GEO = (45.3351274, 28.834014)

# (recipient, address, lat, lng, slot, pickup, [(variety_idx, qty)], note, prepaid_share)
_ORDERS = [
    ('Олена', 'вулиця Шевченка, 20, кв. 4', 45.3588879, 28.8287815, '10:00-12:00', 0, [(0, 7)], 'С 8 марта, мама!', 1.0),
    ('Ирина', 'проспект Миру, 5', 45.358648, 28.8173859, '10:00-12:00', 0, [(1, 5), (2, 4)], '', 0.5),
    ('Наталья', 'Болградська вулиця, 33', 45.3438853, 28.828429, '10:00-12:00', 0, [(3, 11)], '', 0.0),
    ('Анна', 'Хотинська вулиця, 20', 45.3371987, 28.8278503, '10:00-12:00', 0, [(0, 9)], 'Люблю ❤', 1.0),
    ('Марина', 'Бессарабська вулиця, 5', 45.3495809, 28.8307033, '12:00-14:00', 0, [(4, 15)], '', 0.5),
    ('Светлана', 'Покровська вулиця, 9', 45.3431006, 28.8247273, '12:00-14:00', 0, [(1, 3), (5, 4)], '', 1.0),
    ('Юлия', 'Маріупольська вулиця, 15', 45.3577113, 28.8352452, '12:00-14:00', 0, [(2, 7)], 'От коллег', 0.5),
    ('Оксана', 'вулиця Княгині Ольги, 15', 45.3549572, 28.8329068, '12:00-14:00', 0, [(6, 5)], '', 0.0),
    ('Татьяна', 'Соборна вулиця, 33', 45.3403754, 28.8377153, '14:00-16:00', 0, [(0, 25)], 'Спасибо за всё!', 0.5),
    ('Виктория', 'Грецька вулиця, 33', 45.339065, 28.8377492, '14:00-16:00', 0, [(7, 9)], '', 1.0),
    ('Людмила', 'вулиця Айвазовського, 15', 45.3601669, 28.8483489, None, 0, [(3, 5)], '', 0.5),
    ('Дарья', 'Харківська вулиця, 7', 45.359917, 28.8297517, None, 0, [(4, 7), (8, 2)], 'Для самой красивой', 0.0),
    ('Галина', 'Старокілійська вулиця, 41', 45.3496607, 28.8385187, None, 0, [(5, 9)], '', 1.0),
    ('Алина', 'вулиця Січових Стрільців, 33', 45.3513256, 28.8481191, '14:00-16:00', 0, [(9, 11)], '', 0.5),
    ('Вера', 'проспект Суворова, 21 (старое название)', None, None, None, 0, [(1, 7)], '', 0.5),
    ('Кристина', '', None, None, None, 1, [(0, 5)], '', 0.0),
    ('Полина', '', None, None, None, 1, [(2, 9)], 'С праздником', 1.0),
    ('Евгения', 'Семінарська вулиця, 15', 45.3468657, 28.8310558, '16:00-18:00', 0, [(6, 7)], '', 0.5),
]

# Orders left "not assembled" so the assembly board has work on it
_NOT_ASSEMBLED = {1, 5, 7, 13, 17}


def _order_payload(row: tuple, idx: int, varieties: list[int], ribbon_id: int) -> dict:
    """Build the ``create_order`` form dict for one demo row."""
    name, address, lat, lng, slot, pickup, items, note, _ = row
    phone = f'+38050{1000000 + idx:07d}'
    return {
        'customer_phone': phone, 'customer_name': 'Демо-клиент',
        'recipient_name': name, 'recipient_phone': phone,
        'is_pickup': str(pickup), 'delivery_address': address,
        'delivery_lat': lat or '', 'delivery_lng': lng or '',
        'delivery_date': DEMO_DATE, 'desired_time': slot or '',
        'bouquets': [{
            'variety_ids': [str(varieties[v]) for v, _ in items],
            'quantities': [str(q) for _, q in items],
            'ribbon_color_id': str(ribbon_id), 'tissue': 'florist',
            'has_note': bool(note), 'note_text': note,
        }],
    }


def load_demo(db: sqlite3.Connection) -> int:
    """Insert demo orders, payments and settings.

    Args:
        db: Connection to an initialised (schema + seed) database.

    Returns:
        Number of orders created.

    Raises:
        RuntimeError: If the database already contains orders.
    """
    if db.execute('SELECT COUNT(*) FROM orders').fetchone()[0]:
        raise RuntimeError('Database already has orders — demo data is for an empty DB only')
    db.execute("UPDATE tulip_varieties SET stock_total = 200, stock_available = 200")
    db.execute("INSERT OR REPLACE INTO system_settings (key, value) VALUES ('base_address', ?)",
               (BASE_ADDRESS,))
    db.execute("INSERT OR REPLACE INTO system_settings (key, value) VALUES ('base_geo', ?)",
               (f'{BASE_GEO[0]},{BASE_GEO[1]}|{BASE_ADDRESS}',))
    db.commit()
    varieties = [r[0] for r in db.execute('SELECT id FROM tulip_varieties ORDER BY id')]
    ribbon_id = db.execute('SELECT id FROM ribbon_colors ORDER BY id').fetchone()[0]

    for idx, row in enumerate(_ORDERS):
        order_id = create_order(db, _order_payload(row, idx, varieties, ribbon_id))
        total = db.execute('SELECT total_price FROM orders WHERE id = ?', (order_id,)).fetchone()[0]
        if row[-1]:
            record_payment(db, order_id, round(total * row[-1]), 'transfer', 'демо')
        if idx not in _NOT_ASSEMBLED:
            mark_assembled(db, order_id)
    return len(_ORDERS)


if __name__ == '__main__':
    from app import create_app
    from database.db import get_db

    with create_app().app_context():
        print(f'[demo] {load_demo(get_db())} orders created for {DEMO_DATE}')
