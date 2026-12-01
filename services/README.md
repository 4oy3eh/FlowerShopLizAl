# services/

Business logic. Routes stay thin; every rule lives here. Functions raise `ValueError` with a user-readable (Russian) message on rule violations.

| Module | Purpose |
|---|---|
| `order_service.py` | Create/edit/cancel orders, status flow (`mark_assembled`, `advance_status`), price preservation on edit, route detachment on edit |
| `stock_service.py` | Check / reserve / release stock (rules R2, R5, S1, S2) |
| `price_service.py` | Price snapshot at order creation (rule R1) |
| `payment_service.py` | Payment ledger (`record_payment`), payment status rule P1 |
| `assembly_service.py` | Assembly board view-model: piles, pick list, cards |
| `route_service.py` | Trips: create, optimise, manual reorder, remove, status cascade, Google Maps links |
| `route_optimizer.py` | Pure slot-aware TSP heuristic + link chunking (no I/O) |
| `geo_service.py` | Photon suggestions, Nominatim geocoding, OSRM travel-time matrix, offline fallback |
| `dates.py` | Russian date labels, season default date |
