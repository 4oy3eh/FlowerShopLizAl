"""Flask application configuration.

Loaded via ``app.config.from_object('config')``.  All values are consumed
by Flask directly — do not import this module from application code; use
``current_app.config`` instead.

Attributes:
    DATABASE: Absolute path to the SQLite database file.
    DEBUG: Enable Flask debug mode and the Werkzeug auto-reloader.
    SECRET_KEY: Used by Flask to sign session cookies.  Change in
        production (this is a trusted LAN app so the default is
        acceptable for the 2-week campaign).
"""

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# On Render the persistent disk is always mounted at /data — use it directly
# so the DB survives deploys even if DATABASE_PATH env var is not set.
# Locally (no RENDER env) fall back to ./data/flower_shop.db.
if os.environ.get('RENDER'):
    DATABASE = os.environ.get('DATABASE_PATH', '/data/flower_shop.db')
else:
    DATABASE = os.environ.get('DATABASE_PATH') or os.path.join(BASE_DIR, 'data', 'flower_shop.db')
DEBUG = os.environ.get('FLASK_DEBUG', 'true').lower() == 'true'
SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-flower-shop')

# ---------------------------------------------------------------------------
# Seasonal delivery configuration — Valentine's Day + 8 March, 2027
# Override without a code change: SEASON_DATES=2028-02-13,2028-02-14,...
# ---------------------------------------------------------------------------

from services.dates import build_delivery_dates  # noqa: E402

SEASON_DATES = [
    d.strip() for d in os.environ.get(
        'SEASON_DATES', '2027-02-13,2027-02-14,2027-03-07,2027-03-08'
    ).split(',') if d.strip()
]
DELIVERY_DATES = build_delivery_dates(SEASON_DATES)

# ---------------------------------------------------------------------------
# Geocoding / routing (OpenStreetMap-based, no API keys required)
# ---------------------------------------------------------------------------
GEO_CITY = os.environ.get('GEO_CITY', 'Ізмаїл')
# Bounding box (min_lon, min_lat, max_lon, max_lat) used to bias address search
GEO_BBOX = (28.70, 45.28, 28.95, 45.42)
GEO_CENTER = (45.35, 28.84)  # (lat, lon)

TIME_SLOTS = [
    "08:00-10:00", "10:00-12:00", "12:00-14:00",
    "14:00-16:00", "16:00-18:00", "18:00-20:00", "20:00-22:00",
]
