# 🌷 FlowerShop LizAl

**A mobile-first operations app for a seasonal flower business: orders, stock, bouquet assembly, optimised courier routes and payments, used in production by a 4-person team.**

[![CI](https://github.com/4oy3eh/flower-shop-ops/actions/workflows/ci.yml/badge.svg)](https://github.com/4oy3eh/flower-shop-ops/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3-000000?logo=flask)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite)
![HTMX](https://img.shields.io/badge/HTMX-3366CC)

<p align="center">
  <img src="docs/screenshots/demo.gif" width="300" alt="Assemble a bouquet, build an optimised trip, courier collects payment">
  <br>
  <sub>Florist marks a bouquet assembled → dispatcher builds an optimised trip → courier collects the balance at the door.</sub>
</p>

## In production

Built for a tulip business in Izmail, Ukraine, and used to run its whole 8 March season:

**120 orders · 1,600 stems, sold out · ~8 courier trips · 4 people working from their phones**

After the first season I gathered feedback from the team and rebuilt the assembly and delivery flow around how they actually work.

## The problem

A flower season is a two-day peak. Dozens of orders come in through phone and Instagram, there is a fixed amount of stock, and prices change during the season. Every bouquet is different, and one courier delivers across the city within promised time slots. Paper and chat messages led to oversold varieties, forgotten prices, slow assembly and unplanned driving.

## Features

- **Orders in a few taps.** Several bouquets per order, wrapping, ribbon, note card and time slot. Address autocomplete returns real coordinates.
- **Batch assembly board.** Orders are grouped into piles by time slot. A pick list shows the total stems per variety, and each bouquet needs one tap.
- **Optimised courier trips.** The dispatcher ticks the ready orders and the stop order is computed on road travel times, keeping every promised slot.
- **Courier checklist.** The next stop is on top, with one-tap navigation and a call button. Cash collected at the door is recorded, and route statuses update automatically.
- **Stock, payments and dashboard.** Live availability, a payment ledger, outstanding balances and low-stock alerts.

## Technical highlights

- **Route optimisation with time windows** ([`route_optimizer.py`](services/route_optimizer.py)). Promised slots are chained with nearest neighbour, "any time" stops are placed by cheapest insertion, and a 2-opt pass improves the tour while keeping slot order. Pure functions, tested against brute force.
- **Data integrity by design:**
  - Prices are snapshotted when an order is created, so price changes never affect placed orders.
  - Stock is checked and reserved in the same SQLite transaction as the order.
  - Every payment is an immutable ledger row.
- **Free geo stack with graceful degradation.** Photon (autocomplete), Nominatim (geocoding, including renamed streets) and OSRM (road travel times) need no API keys. If they are unavailable, the app falls back to straight-line estimates and manual ordering.
- **Simple on purpose.** Flask, raw SQL, server-rendered HTMX and Tailwind via CDN: no build step, no ORM, no SPA. That is the right tool for a 4-user app that runs two weeks a year, and it keeps hosting and maintenance minimal. Deployed on Render with hourly backups.
- **Tested.** A pytest suite covers the optimiser, the business rules and the courier flow, with network calls mocked. Ruff and GitHub Actions CI run on every push.

## Architecture

```mermaid
flowchart LR
    UI["📱 Phones<br/>Jinja2 + HTMX"] -- "HTML partials" --> R["Flask blueprints"]
    R --> S["Service layer<br/>business rules"]
    S --> DB[("SQLite")]
    S --> O["Route optimiser<br/>(pure functions)"]
    S -. "geocoding, travel times" .-> GEO["Photon · Nominatim · OSRM"]
    UI -. "navigation" .-> GM["Google Maps"]
```

## Screenshots

| Assembly board | Trip planner | Courier checklist | Address autocomplete |
|---|---|---|---|
| <img src="docs/screenshots/assembly.png" width="200"> | <img src="docs/screenshots/planner.png" width="200"> | <img src="docs/screenshots/courier.png" width="200"> | <img src="docs/screenshots/autocomplete.png" width="200"> |

<sub>Demo data: fictional customers on real Izmail streets. The UI is in Russian, the language the team works in.</sub>

## Run locally

```bash
pip install -r requirements-dev.txt
DATABASE_PATH=data/demo.db python -m database.demo   # sample orders
DATABASE_PATH=data/demo.db python app.py             # http://localhost:5000
pytest
```

---

<sub>Русская версия: [README_RU.md](README_RU.md) · All rights reserved, source published for review.</sub>
