# Changelog

## [2.0.0] — 2026-12-01 — field-feedback release (season 2027)

### Added
- Batch assembly board (`/assembly`): orders grouped into piles per time slot / "any time" / pickup, pick list of stems per variety, one "Собран ✓" tap per order with undo.
- Trip planner: dispatcher ticks ready orders (including "any time") to build a courier trip.
- Route optimiser: slot-aware nearest neighbour + cheapest insertion + 2-opt on OSRM road times, straight-line fallback.
- Address autocomplete (Photon) with stored coordinates; Nominatim geocoding for typed addresses (handles renamed streets).
- Courier checklist: next stop first, per-stop navigation, call button, balance collected at the door recorded as a payment, missed/postponed stops move to the end.
- Google Maps overview split into overlapping legs of ≤ 9 points.
- Season dates configurable via `SEASON_DATES` (2027: 13–14 Feb + 7–8 Mar), Russian date labels.
- Demo data script, pytest suite (22 tests), ruff, GitHub Actions CI.

### Changed
- Order flow is `new → ready → delivering → delivered`; route start/finish cascade to orders automatically.
- Order numbers use the season (delivery) year.

### Fixed
- Delivery orders without a time slot could never be routed.
- Editing an order re-priced it at current prices (rule R1); now original unit prices are kept.
- Edited address/date/slot/pickup left the order on a stale route.
- Payment status did not follow changes to the order total.
- Saving on the recipients page turned pickup orders into deliveries (+ delivery fee).
- Stems of `done` orders reappeared as available after a stock edit.
- Dashboard "to receive" was reduced by overpayments.
- Cancelling a routed order left a gap in stop numbering.
