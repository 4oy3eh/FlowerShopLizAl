# 🌷 FlowerShop LizAl

**Operations system for a seasonal flower business: orders, stock, batch assembly, optimised courier routes and payments, on a phone.**

[![CI](https://github.com/4oy3eh/FlowerShopLizAl/actions/workflows/ci.yml/badge.svg)](https://github.com/4oy3eh/FlowerShopLizAl/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3-000000?logo=flask)
![SQLite](https://img.shields.io/badge/SQLite-single%20file-003B57?logo=sqlite)
![HTMX](https://img.shields.io/badge/HTMX-mobile--first-3366CC)

> Russian version: [README_RU.md](README_RU.md)

<p align="center">
  <img src="docs/screenshots/assembly.png" width="240" alt="Batch assembly board">
  &nbsp;
  <img src="docs/screenshots/planner.png" width="240" alt="Trip planner">
  &nbsp;
  <img src="docs/screenshots/courier.png" width="240" alt="Courier checklist">
</p>

---

## Used in production

A small tulip business in Izmail, Ukraine sells flowers for International Women's Day (8 March).
Four people ran the whole season from their phones with this app:

| | |
|---|---|
| 🌷 Stems sold | **1,600** (sold out) |
| 🧾 Orders | **120** |
| 💶 Revenue | **≈ €800** |
| 📦 Operations | **2 days** (7–8 March), deliveries on 1 day |
| 🚗 Courier trips | **≈ 8** |

The 2027 season adds Valentine's Day (13–14 Feb) to 8 March.

## The problem

Before the app, everything ran on paper and chat messages. That meant:

- **Overselling.** Nobody knew how many stems of each variety were still free.
- **Price confusion.** Prices change during the season, so the price a customer was quoted got lost.
- **Slow assembly.** Florists had to work out what each bouquet needed: varieties, wrapping, ribbon, the text of the card.
- **Wasted driving.** The courier got a list of addresses with no order to them, and the remaining balance was collected in cash nobody recorded.

## What it does

| Role | Feature |
|---|---|
| **Operator** | Takes an order in under a minute on a phone: several bouquets per order, wrapping, ribbon, note card, time slot. Address **autocomplete** returns real coordinates. Stock is checked and reserved in the same transaction. |
| **Florist** | **Batch assembly board.** Orders for a day are grouped into piles (one per time slot, "any time", pickup). A pick list shows the total stems per variety. Each order has **one "Assembled ✓" tap**. |
| **Dispatcher** | Ticks the ready orders for a trip. Stops are **ordered automatically** (road travel times, without breaking promised time slots). Stops can be reordered or removed by hand. |
| **Courier** | **Checklist:** next stop on top, one-tap navigation, call button, and the remaining balance recorded as a payment (cash or transfer) at the door. The route and order statuses update themselves. |
| **Owner** | Dashboard: revenue received and outstanding, unpaid orders, low stock, stems per day. |

## Iterating on field feedback (v2)

After the first season I collected the problems the team actually hit and fixed them:

| Feedback from the field | Change |
|---|---|
| "Clicking *Next → Next → Next* for every order is a conveyor belt, not how we work." | Replaced the step-by-step status pipeline with the **batch assembly board** and one tap per order. |
| "The driver needs a checklist in a sensible order." | Built a **slot-aware route optimiser** and a mobile **courier checklist**. |
| Google Maps links broke on trips with more than ~10 stops. | Long trips are split into **overlapping ≤9-point legs**, plus per-stop navigation. |
| Orders with no time slot never appeared in any route. | "Any time" orders are **inserted wherever they're cheapest** on the way. |
| The balance collected at the door was never recorded. | The courier records the **payment in the same tap** as "delivered". |
| Editing an order re-priced it at the current, higher price. | Edits **keep the original unit prices**; only newly added varieties use the current price. |
| An edited address left the order on a stale route. | Changing the address, date, slot or pickup flag **takes the order off its route**. |

## Engineering highlights

- **Price snapshotting.** The price is copied into the order when it's created and never read from the live price list again, so dynamic pricing can't change orders that are already placed.
- **Transactional stock.** Every write — create, edit, cancel — checks, reserves and releases stock in **one SQLite transaction**. Overselling is impossible by construction.
- **Payment ledger.** Money is never written straight into an order. Every payment is a row in `payment_log`, and the order's status is derived from those rows.
- **Route optimiser** ([`services/route_optimizer.py`](services/route_optimizer.py)): a TSP variant with ordered time windows, written as pure functions and tested against brute force on small inputs.
  1. Stops with a time slot are chained, slot by slot, with **nearest neighbour**.
  2. "Any time" stops are placed by **cheapest insertion**.
  3. A **2-opt** pass shortens the tour and rejects any move that would visit a later slot before an earlier one.
- **No API keys, graceful degradation.**
  - [Photon](https://photon.komoot.io) suggests addresses as you type.
  - [Nominatim](https://nominatim.org) geocodes addresses typed by hand. It even resolves streets renamed since 2016.
  - [OSRM](https://project-osrm.org) provides road travel-time matrices.

  If any of them is down, the app falls back to straight-line estimates or manual ordering. The network is mocked in tests.
- **Status cascade instead of clicking.** The courier's first tap starts the route, and the last one completes it.
- **Deliberately boring stack.** Flask, raw SQL, HTMX and Tailwind from a CDN: no build step, no ORM, no SPA. Four people use it for two weeks a year, so operational simplicity was the main requirement.

## Architecture

```mermaid
flowchart LR
    subgraph Phone["📱 Phones (iOS Safari)"]
        UI["Jinja2 + HTMX<br/>mobile-first pages"]
    end
    subgraph Flask["Flask app"]
        R["routes/*<br/>blueprints per module"]
        S["services/*<br/>business rules"]
        O["route_optimizer<br/>(pure functions)"]
    end
    DB[("SQLite<br/>single file + hourly backups")]
    GEO["Photon · Nominatim · OSRM<br/>(OpenStreetMap)"]
    GM["Google Maps<br/>navigation links"]

    UI -- "HTML / HTMX partials" --> R
    R --> S --> DB
    S --> O
    S -. "geocode, travel times" .-> GEO
    UI -. "deep links" .-> GM
```

```mermaid
erDiagram
    customers ||--o{ orders : places
    orders ||--|{ order_bouquets : contains
    order_bouquets ||--|{ order_items : "made of"
    tulip_varieties ||--o{ order_items : "priced snapshot"
    delivery_routes ||--o{ orders : "stops (route_order)"
    orders ||--o{ payment_log : "paid by"
```

Order lifecycle: `new → ready` (one tap on the assembly board) `→ delivering` (automatic when the trip starts) `→ delivered` (courier) `→ done`. `cancelled` releases the stock; prepayments are not refunded (a business rule).

## Screenshots

| Address autocomplete | Trip detail | Dashboard |
|---|---|---|
| <img src="docs/screenshots/autocomplete.png" width="240"> | <img src="docs/screenshots/route.png" width="240"> | <img src="docs/screenshots/dashboard.png" width="380"> |

*All screenshots use demo data: fictional customers on real Izmail streets.*

## Run it locally

```bash
pip install -r requirements-dev.txt

# Optional: load ~18 demo orders for 8 March into a separate DB
DATABASE_PATH=data/demo.db python -m database.demo

DATABASE_PATH=data/demo.db python app.py     # → http://localhost:5000
```

```bash
pytest -q        # 22 tests: optimiser, assembly, editing rules, courier flow
ruff check .
```

| Env variable | Default | Purpose |
|---|---|---|
| `DATABASE_PATH` | `data/flower_shop.db` | SQLite file |
| `SEASON_DATES` | `2027-02-13,2027-02-14,2027-03-07,2027-03-08` | Delivery days shown in the UI |
| `GEO_CITY` | `Ізмаїл` | City appended when geocoding |
| `FLASK_DEBUG` | `true` | Debug mode |

**Deploy:** [`render.yaml`](render.yaml) deploys to Render with a persistent disk for the SQLite file. A gunicorn worker serves the app, and APScheduler backs up the database every hour.

## Project structure

```
app.py                  Flask factory, dashboard, backup scheduler
config.py               Season dates, geo settings
database/               schema.sql, migrations, seed + demo data
routes/                 Blueprints: orders, assembly, delivery+courier, inventory, payments, pricing, geo
services/               Business logic: orders, stock, prices, payments, assembly, routes, geo, optimiser
templates/              Jinja2 + HTMX, mobile-first
tests/                  pytest suite (network mocked)
docs/screenshots/       README images
```

## License

All rights reserved. The source is published for review.
