# routes/

Flask blueprints — request parsing and template rendering only; logic is in `services/`.

| Blueprint | Prefix | Purpose |
|---|---|---|
| `orders.py` | `/orders` | Order form, list, detail, edit, recipients, print views |
| `assembly.py` | `/assembly` | Batch assembly board (HTMX one-tap) |
| `delivery.py` | `/routes`, `/courier` | Trip planner and detail; courier checklist |
| `inventory.py` | `/inventory` | Stock per variety |
| `payments.py` | `/payments` | Payment entry and overview |
| `pricing.py` | `/pricing` | Prices and settings |
| `geo.py` | `/geo` | Address autocomplete JSON |
