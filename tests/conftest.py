"""Shared pytest fixtures: an isolated app + DB per test, no network."""

import pytest

from services import geo_service


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Block every external geo call; tests exercise the offline fallbacks."""
    monkeypatch.setattr(geo_service, '_get_json', lambda url, params: None)


@pytest.fixture()
def app(tmp_path, monkeypatch):
    """Flask app bound to a fresh SQLite file with seed data."""
    monkeypatch.setenv('DATABASE_PATH', str(tmp_path / 'test.db'))
    monkeypatch.setenv('FLASK_DEBUG', 'false')
    import importlib

    import config
    importlib.reload(config)
    from app import create_app
    monkeypatch.setattr('app._start_scheduler', lambda db_path: None)
    application = create_app()
    application.config['DATABASE'] = str(tmp_path / 'test.db')
    with application.app_context():
        yield application


@pytest.fixture()
def db(app):
    """Request-scoped DB connection inside the app context."""
    from database.db import get_db
    return get_db()


@pytest.fixture()
def client(app):
    """Flask test client."""
    return app.test_client()


def _ids(db) -> tuple[list[int], int]:
    varieties = [r[0] for r in db.execute('SELECT id FROM tulip_varieties ORDER BY id')]
    ribbon = db.execute('SELECT id FROM ribbon_colors ORDER BY id').fetchone()[0]
    return varieties, ribbon


@pytest.fixture()
def make_order(db):
    """Factory creating an order through the real service layer."""
    from services.order_service import create_order

    def _make(qty: int = 5, slot: str = '', pickup: bool = False,
              address: str = 'вулиця Шевченка, 20', lat=45.3589, lng=28.8288,
              date: str = '2027-03-08', variety_idx: int = 0) -> int:
        varieties, ribbon = _ids(db)
        return create_order(db, {
            'customer_phone': '+380501234567', 'recipient_name': 'Тест',
            'recipient_phone': '+380501234567', 'is_pickup': '1' if pickup else '0',
            'delivery_address': '' if pickup else address,
            'delivery_lat': lat or '', 'delivery_lng': lng or '',
            'delivery_date': date, 'desired_time': slot,
            'bouquets': [{
                'variety_ids': [str(varieties[variety_idx])], 'quantities': [str(qty)],
                'ribbon_color_id': str(ribbon), 'tissue': 'none', 'has_note': False,
            }],
        })
    return _make
