# database/

| File | Purpose |
|---|---|
| `schema.sql` | Full schema (`CREATE TABLE IF NOT EXISTS`), run on every start |
| `db.py` | Per-request SQLite connection, idempotent migrations (`run_migrations`) |
| `seed.py` | Reference data (varieties, wrapping, ribbons, settings) on first run |
| `demo.py` | Demo orders for local runs and screenshots — `python -m database.demo` (empty DB only) |
