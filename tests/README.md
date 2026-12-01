# tests/

pytest suite. Each test gets a fresh SQLite file; all geo network calls are blocked (`conftest.py`) so offline fallbacks are exercised.

| File | Covers |
|---|---|
| `test_route_optimizer.py` | Optimality on small inputs (vs brute force), slot order, flexible insertion, link chunking |
| `test_orders.py` | One-tap assembly, price preservation on edit, route detachment, pickup flag, stock rules |
| `test_delivery.py` | Trip creation rules, unresolved addresses, map legs, courier payment + status cascade |
| `test_dates.py` | Season dates and labels |

Run: `pytest -q`
