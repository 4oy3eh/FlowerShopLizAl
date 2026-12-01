# templates/

Jinja2 + HTMX, mobile-first (iPhone Safari), Tailwind via CDN. Files starting with `_` are partials used for HTMX swaps.

| Folder | Pages |
|---|---|
| `orders/` | New order wizard, list, detail, edit, recipients, single-order prints |
| `assembly/` | Assembly board, card, pick list |
| `delivery/` | Trip planner, trip detail |
| `courier/` | Courier checklist (`_body.html` is swapped after every tap) |
| `inventory/`, `payments/`, `pricing/` | Stock, payments, prices |
| `print/` | Route sheet, labels, assembly sheet |

`base.html` contains the navigation and the shared address-autocomplete script (`<textarea data-geo>`).
