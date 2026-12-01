"""Russian date formatting and season-date helpers.

Kept dependency-free so that :mod:`config` can import it.
"""

from datetime import date

_MONTHS_GENITIVE = [
    'января', 'февраля', 'марта', 'апреля', 'мая', 'июня',
    'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря',
]
_MONTHS_SHORT = [
    'янв', 'фев', 'мар', 'апр', 'мая', 'июн',
    'июл', 'авг', 'сен', 'окт', 'ноя', 'дек',
]


def ru_date(iso_value: str | None, short: bool = False) -> str:
    """Format an ISO date (``YYYY-MM-DD…``) as a Russian day-month string.

    Args:
        iso_value: ISO date or datetime string; only the first 10 chars are used.
        short: Use abbreviated month names (``'14 фев'``) instead of the
            genitive form (``'14 февраля'``).

    Returns:
        Formatted string, or ``''`` when the value is empty or malformed.
    """
    if not iso_value:
        return ''
    try:
        parsed = date.fromisoformat(str(iso_value)[:10])
    except ValueError:
        return str(iso_value)
    months = _MONTHS_SHORT if short else _MONTHS_GENITIVE
    return f'{parsed.day} {months[parsed.month - 1]}'


def build_delivery_dates(iso_dates: list[str]) -> list[dict]:
    """Turn a list of ISO dates into ``{"value", "label"}`` dicts for the UI.

    Args:
        iso_dates: Season delivery dates, e.g. ``['2027-02-14', '2027-03-08']``.

    Returns:
        List of dicts with the ISO ``value`` and a short Russian ``label``.
    """
    return [{'value': d, 'label': ru_date(d, short=True)} for d in iso_dates]


def pick_default_date(iso_dates: list[str], today: date | None = None) -> str:
    """Choose the delivery date a new order should default to.

    Returns the first season date that is today or later, so operators taking
    Valentine's orders in early February are not defaulted to 8 March.  After
    the season ends, the last date is returned.

    Args:
        iso_dates: Season delivery dates in ascending order.
        today: Override for the current date (used by tests).

    Returns:
        ISO date string.
    """
    today_iso = (today or date.today()).isoformat()
    for value in iso_dates:
        if value >= today_iso:
            return value
    return iso_dates[-1]
