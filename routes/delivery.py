"""Delivery route management and courier mobile interface.

Contains two Flask Blueprints:
    ``delivery_bp`` — dispatcher/admin views (``/routes``)
    ``courier_bp``  — mobile courier checklist (``/courier``)

Dispatcher endpoints:
    GET  /routes/?date=                     — ready orders to pick + trip list
    POST /routes/create                     — create a trip from checked orders
    GET  /routes/<id>                       — trip detail / stop order
    POST /routes/<id>/start                 — courier left (cascade to orders)
    POST /routes/<id>/optimize              — recompute stop order
    POST /routes/<id>/stop/<oid>/move       — manual ↑/↓
    POST /routes/<id>/stop/<oid>/remove     — take an order off the trip
    GET  /routes/<id>/print/...             — printable sheets (new tab)

Courier endpoints:
    GET  /courier/<route_id>                           — checklist view
    POST /courier/<route_id>/stop/<order_id>/delivered — delivered (+ payment)
    POST /courier/<route_id>/stop/<order_id>/missed    — couldn't reach recipient
    POST /courier/<route_id>/stop/<order_id>/postpone  — defer stop
"""

from datetime import datetime
from urllib.parse import quote as url_quote

from flask import Blueprint, flash, redirect, render_template, request

from config import DELIVERY_DATES, SEASON_DATES, TIME_SLOTS
from database.db import get_db
from services.assembly_service import PILE_ANYTIME, pile_for
from services.dates import pick_default_date
from services.payment_service import record_payment
from services.route_service import (
    complete_if_done,
    create_route,
    maps_links,
    move_stop,
    navigate_url,
    optimize_route,
    remove_from_route,
    start_route,
)

delivery_bp = Blueprint('delivery', __name__, url_prefix='/routes')

ROUTE_STATUS_LABELS = {
    'planning':    'Планирование',
    'loading':     'Загрузка',
    'in_progress': 'В пути',
    'completed':   'Завершён',
}

ROUTE_STATUS_COLORS = {
    'planning':    'bg-blue-100 text-blue-700',
    'loading':     'bg-amber-100 text-amber-700',
    'in_progress': 'bg-orange-100 text-orange-700',
    'completed':   'bg-green-100 text-green-700',
}

ORDER_STATUS_LABELS = {
    'new':        'Новый',
    'confirmed':  'Подтверждён',
    'assembling': 'Сборка',
    'ready':      'Готов',
    'delivering': 'Доставка',
    'delivered':  'Доставлен',
    'done':       'Завершён',
    'cancelled':  'Отменён',
}

ORDER_STATUS_COLORS = {
    'new':        'bg-blue-100 text-blue-700',
    'confirmed':  'bg-amber-100 text-amber-700',
    'assembling': 'bg-violet-100 text-violet-700',
    'ready':      'bg-green-100 text-green-700',
    'delivering': 'bg-orange-100 text-orange-700',
    'delivered':  'bg-teal-100 text-teal-700',
    'done':       'bg-gray-100 text-gray-600',
    'cancelled':  'bg-red-100 text-red-700',
}

PAYMENT_LABELS = {
    'unpaid':   'Не оплачен',
    'partial':  'Предоплата',
    'paid':     'Оплачен',
    'overpaid': 'Переплата',
}

PAYMENT_COLORS = {
    'unpaid':   'bg-red-100 text-red-700',
    'partial':  'bg-amber-100 text-amber-700',
    'paid':     'bg-green-100 text-green-700',
    'overpaid': 'bg-teal-100 text-teal-700',
}

_HELPERS = {
    'ROUTE_STATUS_LABELS': ROUTE_STATUS_LABELS,
    'ROUTE_STATUS_COLORS': ROUTE_STATUS_COLORS,
    'ORDER_STATUS_LABELS': ORDER_STATUS_LABELS,
    'ORDER_STATUS_COLORS': ORDER_STATUS_COLORS,
    'PAYMENT_LABELS':      PAYMENT_LABELS,
    'PAYMENT_COLORS':      PAYMENT_COLORS,
    'navigate_url':        navigate_url,
}


@delivery_bp.context_processor
def _inject_helpers() -> dict:
    """Inject route/order/payment display helpers into every delivery template."""
    return _HELPERS


def _max_orders(db) -> int:
    """Car capacity from ``system_settings`` (default 15)."""
    row = db.execute(
        "SELECT value FROM system_settings WHERE key = 'max_bouquets_per_route'"
    ).fetchone()
    return int(row['value']) if row else 15


# ---------------------------------------------------------------------------
# GET /routes  — pick ready orders for a new trip + list of trips
# ---------------------------------------------------------------------------

def _candidate_groups(db, delivery_date: str) -> list[dict]:
    """Ready, unrouted delivery orders for a date, grouped by promised slot."""
    rows = db.execute(
        """SELECT id, order_number, recipient_name, delivery_address,
                  desired_time, lat
             FROM orders
            WHERE order_status = 'ready' AND is_pickup = 0
              AND route_id IS NULL AND delivery_date = ?
            ORDER BY id""",
        (delivery_date,),
    ).fetchall()
    groups: dict[str, dict] = {}
    for row in rows:
        key, label = pile_for(False, row['desired_time'])
        groups.setdefault(key, {'key': key, 'label': label, 'orders': []})['orders'].append(row)
    order = {slot: i for i, slot in enumerate(TIME_SLOTS)}
    return sorted(groups.values(), key=lambda g: order.get(g['key'], len(TIME_SLOTS)))


@delivery_bp.route('/', strict_slashes=False)
def route_list() -> str:
    """Render the trip planner for a date and the list of existing trips.

    Returns:
        Rendered ``delivery/index.html`` template.
    """
    db = get_db()
    delivery_date = request.args.get('date') or pick_default_date(SEASON_DATES)
    routes = db.execute(
        """SELECT r.*,
                  (SELECT COUNT(*) FROM orders o
                    WHERE o.route_id = r.id
                      AND o.order_status IN ('delivered', 'done')) AS delivered_count
             FROM delivery_routes r
            WHERE r.delivery_date = ?
            ORDER BY r.route_number""",
        (delivery_date,),
    ).fetchall()
    not_assembled = db.execute(
        """SELECT COUNT(*) FROM orders
            WHERE delivery_date = ? AND is_pickup = 0
              AND order_status IN ('new', 'confirmed', 'assembling')""",
        (delivery_date,),
    ).fetchone()[0]
    return render_template(
        'delivery/index.html',
        routes=routes,
        groups=_candidate_groups(db, delivery_date),
        not_assembled=not_assembled,
        delivery_date=delivery_date,
        delivery_dates=DELIVERY_DATES,
        max_orders=_max_orders(db),
        anytime_key=PILE_ANYTIME,
    )


@delivery_bp.route('/create', methods=['POST'])
def create_route_view():
    """Create a trip from the orders the dispatcher checked.

    Returns:
        Redirect to the new trip, or back to the planner on error.
    """
    db = get_db()
    date_value = request.form.get('delivery_date', '')
    try:
        order_ids = [int(v) for v in request.form.getlist('order_ids')]
        route_id = create_route(db, order_ids, _max_orders(db))
    except ValueError as exc:
        flash(str(exc), 'error')
        return redirect(f'/routes?date={date_value}')
    unresolved = db.execute(
        'SELECT COUNT(*) FROM orders WHERE route_id = ? AND lat IS NULL', (route_id,)
    ).fetchone()[0]
    if unresolved:
        flash(f'Маршрут построен. {unresolved} адрес(а) не найдены на карте — '
              'поставьте их вручную кнопками ↑↓', 'warning')
    else:
        flash('Маршрут построен в оптимальном порядке', 'success')
    return redirect(f'/routes/{route_id}')


# ---------------------------------------------------------------------------
# GET /routes/<id>  — trip detail
# ---------------------------------------------------------------------------

def _route_stops(db, route_id: int) -> list:
    """All stops of a trip with display fields, in visiting order."""
    return db.execute(
        """SELECT o.id, o.order_number, o.route_order,
                  o.recipient_name, o.recipient_phone,
                  o.delivery_address, o.desired_time, o.lat, o.lng,
                  o.order_status, o.payment_status,
                  o.total_price, o.paid_amount, o.has_note, o.notes
             FROM orders o
            WHERE o.route_id = ?
            ORDER BY o.route_order""",
        (route_id,),
    ).fetchall()


def _qr_url(link: str, size: int = 200) -> str:
    """QR image URL that encodes a Google Maps link (for printing)."""
    return ('https://api.qrserver.com/v1/create-qr-code/'
            f'?size={size}x{size}&data={url_quote(link, safe="")}')


@delivery_bp.route('/<int:route_id>')
def route_detail(route_id: int):
    """Render a trip with its stops, navigation links and dispatcher actions.

    Args:
        route_id: Primary key of the delivery route.

    Returns:
        Rendered ``delivery/detail.html`` or a redirect if not found.
    """
    db = get_db()
    route = db.execute('SELECT * FROM delivery_routes WHERE id = ?', (route_id,)).fetchone()
    if route is None:
        flash('Маршрут не найден', 'error')
        return redirect('/routes')
    links = maps_links(db, route_id)
    return render_template(
        'delivery/detail.html',
        route=route,
        stops=_route_stops(db, route_id),
        links=links,
        qr_url=_qr_url(links[0]) if links else '',
    )


@delivery_bp.route('/<int:route_id>/start', methods=['POST'])
def start_route_view(route_id: int):
    """Mark the courier as departed: all ready stops become ``delivering``."""
    start_route(get_db(), route_id)
    return redirect(f'/routes/{route_id}')


@delivery_bp.route('/<int:route_id>/optimize', methods=['POST'])
def optimize_route_view(route_id: int):
    """Recompute the stop order (e.g. after fixing an address)."""
    result = optimize_route(get_db(), route_id)
    if result['source'] == 'straight-line':
        flash('Сервис дорог недоступен — порядок посчитан по прямой', 'warning')
    else:
        flash('Порядок пересчитан', 'success')
    return redirect(f'/routes/{route_id}')


@delivery_bp.route('/<int:route_id>/stop/<int:order_id>/move', methods=['POST'])
def move_stop_view(route_id: int, order_id: int):
    """Move a stop one position up (``dir=-1``) or down (``dir=1``)."""
    direction = -1 if request.form.get('dir') == '-1' else 1
    try:
        move_stop(get_db(), route_id, order_id, direction)
    except ValueError as exc:
        flash(str(exc), 'error')
    return redirect(f'/routes/{route_id}#stop-{order_id}')


@delivery_bp.route('/<int:route_id>/stop/<int:order_id>/remove', methods=['POST'])
def remove_stop_view(route_id: int, order_id: int):
    """Take an order off this trip (it returns to the planner as ready)."""
    remove_from_route(get_db(), order_id)
    flash('Заказ убран из маршрута', 'warning')
    return redirect(f'/routes/{route_id}')


# ---------------------------------------------------------------------------
# Print views — open in new tab, window.print() fires automatically
# ---------------------------------------------------------------------------

def _fetch_route_or_404(db, route_id):
    """Fetch a delivery route row by ID.

    Args:
        db: Active SQLite connection.
        route_id: Primary key of the delivery route.

    Returns:
        ``sqlite3.Row`` for the route, or ``None`` if not found.  The
        caller is responsible for checking and returning a 404 response.
    """
    route = db.execute(
        'SELECT * FROM delivery_routes WHERE id = ?', (route_id,)
    ).fetchone()
    return route  # caller checks for None


def _fetch_stops_full(db, route_id):
    """Fetch all stops for a route with ribbon and wrapping display names.

    Used by the route sheet print view where both wrapping and ribbon info
    are needed for assembly reference.

    Args:
        db: Active SQLite connection.
        route_id: Primary key of the delivery route.

    Returns:
        List of ``sqlite3.Row`` objects ordered by ``route_order``.
    """
    return db.execute(
        """SELECT o.id, o.order_number, o.route_order,
                  o.recipient_name, o.recipient_phone,
                  o.delivery_address, o.desired_time,
                  o.order_status, o.payment_status,
                  o.total_price, o.paid_amount,
                  o.has_note,
                  w.name AS wrapping_name,
                  r.name AS ribbon_name
             FROM orders o
             LEFT JOIN wrapping_options w ON o.wrapping_id      = w.id
             JOIN  ribbon_colors r        ON o.ribbon_color_id  = r.id
            WHERE o.route_id = ?
            ORDER BY o.route_order""",
        (route_id,),
    ).fetchall()


@delivery_bp.route('/<int:route_id>/print/route-sheet')
def print_route_sheet(route_id):
    """Render the printable route sheet with Google Maps QR code.

    Args:
        route_id: Primary key of the delivery route.

    Returns:
        Rendered ``print/route_sheet.html`` template, or HTTP 404.
    """
    db    = get_db()
    route = _fetch_route_or_404(db, route_id)
    if route is None:
        return 'Маршрут не найден', 404

    stops = _fetch_stops_full(db, route_id)
    links = maps_links(db, route_id)
    qr_url = _qr_url(links[0], 220) if links else ''
    return render_template('print/route_sheet.html', route=route, stops=stops, qr_url=qr_url)


@delivery_bp.route('/<int:route_id>/print/labels')
def print_labels(route_id):
    """Render printable delivery labels for all stops in a route.

    Args:
        route_id: Primary key of the delivery route.

    Returns:
        Rendered ``print/labels.html`` template, or HTTP 404.
    """
    db    = get_db()
    route = _fetch_route_or_404(db, route_id)
    if route is None:
        return 'Маршрут не найден', 404

    stops = db.execute(
        """SELECT o.order_number, o.route_order,
                  o.recipient_name, o.recipient_phone,
                  o.delivery_address, o.desired_time,
                  o.total_price, o.paid_amount, o.payment_status
             FROM orders o
            WHERE o.route_id = ?
            ORDER BY o.route_order""",
        (route_id,),
    ).fetchall()
    return render_template('print/labels.html', route=route, stops=stops)


@delivery_bp.route('/<int:route_id>/print/assembly')
def print_assembly_sheet(route_id):
    """Render the printable assembly sheet listing every order in a route.

    Args:
        route_id: Primary key of the delivery route.

    Returns:
        Rendered ``print/assembly_sheet.html`` template, or HTTP 404.
    """
    db    = get_db()
    route = _fetch_route_or_404(db, route_id)
    if route is None:
        return 'Маршрут не найден', 404

    orders = db.execute(
        """SELECT o.id, o.order_number, o.route_order,
                  o.recipient_name, o.desired_time,
                  o.has_note, o.note_text, o.tissue,
                  w.name AS wrapping_name,
                  r.name AS ribbon_name
             FROM orders o
             LEFT JOIN wrapping_options w ON o.wrapping_id     = w.id
             JOIN  ribbon_colors r        ON o.ribbon_color_id = r.id
            WHERE o.route_id = ?
            ORDER BY o.route_order""",
        (route_id,),
    ).fetchall()

    # Fetch flower items for every order in one pass
    order_items = {}
    for order in orders:
        order_items[order['id']] = db.execute(
            """SELECT oi.quantity,
                      tv.name  AS variety_name,
                      tv.color AS variety_color
                 FROM order_items oi
                 JOIN tulip_varieties tv ON oi.variety_id = tv.id
                WHERE oi.order_id = ?
                ORDER BY tv.name""",
            (order['id'],),
        ).fetchall()

    return render_template(
        'print/assembly_sheet.html',
        route=route,
        orders=orders,
        order_items=order_items,
    )


# ===========================================================================
# Courier Blueprint  —  /courier/<route_id>
# Mobile checklist for the driver.  Every tap re-renders the whole list so
# the "next stop" highlight and progress always stay correct.
# ===========================================================================

courier_bp = Blueprint('courier', __name__, url_prefix='/courier')


@courier_bp.context_processor
def _inject_courier_helpers() -> dict:
    """Courier templates share the dispatcher display helpers."""
    return _HELPERS


def _courier_context(db, route_id: int) -> dict | None:
    """Collect everything the courier checklist needs.

    Pending stops come first in visiting order; finished ones sink to the
    bottom.  The first pending stop is the "next" one.

    Returns:
        Template context dict, or ``None`` if the route does not exist.
    """
    route = db.execute('SELECT * FROM delivery_routes WHERE id = ?', (route_id,)).fetchone()
    if route is None:
        return None
    stops = _route_stops(db, route_id)
    pending = [s for s in stops if s['order_status'] in ('ready', 'delivering')]
    finished = [s for s in stops if s['order_status'] not in ('ready', 'delivering')]
    return {
        'route': route,
        'route_id': route_id,
        'pending': pending,
        'finished': finished,
        'next_id': pending[0]['id'] if pending else None,
        'total': len(stops),
        'delivered_count': len(finished),
        'links': maps_links(db, route_id),
    }


def _render_body(db, route_id: int, error: str | None = None) -> str:
    """Render the HTMX-swappable checklist body (with an optional error)."""
    return render_template('courier/_body.html', error=error,
                           **_courier_context(db, route_id))


def _stop_in_route(db, route_id: int, order_id: int) -> bool:
    """Guard: the order must belong to this route."""
    return db.execute(
        'SELECT 1 FROM orders WHERE id = ? AND route_id = ?', (order_id, route_id)
    ).fetchone() is not None


@courier_bp.route('/<int:route_id>')
def courier_view(route_id: int):
    """Render the courier checklist for a trip.

    Args:
        route_id: Primary key of the delivery route.

    Returns:
        Rendered ``courier/route.html`` or a redirect if not found.
    """
    db = get_db()
    context = _courier_context(db, route_id)
    if context is None:
        flash('Маршрут не найден', 'error')
        return redirect('/routes')
    context['sibling_routes'] = db.execute(
        'SELECT id, route_number FROM delivery_routes WHERE delivery_date = ? ORDER BY route_number',
        (context['route']['delivery_date'],),
    ).fetchall()
    return render_template('courier/route.html', **context)


def _record_cash(db, order_id: int) -> None:
    """Record the payment the courier collected, if any was entered."""
    try:
        amount = float((request.form.get('amount') or '0').replace(',', '.'))
    except ValueError:
        raise ValueError('Неверная сумма') from None
    if amount > 0:
        payment_type = request.form.get('payment_type', 'cash')
        record_payment(db, order_id, amount, payment_type, received_by='курьер')


@courier_bp.route('/<int:route_id>/stop/<int:order_id>/delivered', methods=['POST'])
def courier_delivered(route_id: int, order_id: int) -> str:
    """HTMX: mark a stop delivered, recording the collected payment.

    The first courier tap also starts the route (orders → ``delivering``);
    the last one completes it.  Returns the re-rendered checklist body.
    """
    db = get_db()
    if not _stop_in_route(db, route_id, order_id):
        return _render_body(db, route_id)
    start_route(db, route_id)
    try:
        _record_cash(db, order_id)
    except ValueError as exc:
        return _render_body(db, route_id, str(exc))
    db.execute(
        """UPDATE orders SET order_status = 'delivered', updated_at = datetime('now')
            WHERE id = ?""",
        (order_id,),
    )
    db.commit()
    complete_if_done(db, route_id)
    return _render_body(db, route_id)


def _append_note(db, order_id: int, marker: str) -> None:
    """Append a time-stamped marker to ``orders.notes`` (no commit)."""
    entry = f'{marker} {datetime.now().strftime("%H:%M")}'
    db.execute(
        """UPDATE orders
              SET notes = CASE WHEN notes IS NULL OR notes = '' THEN ?
                               ELSE notes || ' | ' || ? END,
                  updated_at = datetime('now')
            WHERE id = ?""",
        (entry, entry, order_id),
    )


def _mark(route_id: int, order_id: int, marker: str) -> str:
    """Shared handler for "missed" / "postpone" taps.

    The stop is moved to the end of the queue so the courier continues with
    the next address and comes back to it later.
    """
    db = get_db()
    if _stop_in_route(db, route_id, order_id):
        start_route(db, route_id)
        _append_note(db, order_id, marker)
        db.execute(
            """UPDATE orders
                  SET route_order = (SELECT MAX(route_order) + 1 FROM orders WHERE route_id = ?)
                WHERE id = ?""",
            (route_id, order_id),
        )
        db.commit()
    return _render_body(db, route_id)


@courier_bp.route('/<int:route_id>/stop/<int:order_id>/missed', methods=['POST'])
def courier_missed(route_id: int, order_id: int) -> str:
    """HTMX: record a failed attempt to reach the recipient."""
    return _mark(route_id, order_id, 'Не дозвонился')


@courier_bp.route('/<int:route_id>/stop/<int:order_id>/postpone', methods=['POST'])
def courier_postpone(route_id: int, order_id: int) -> str:
    """HTMX: defer a stop (stays pending, note is logged)."""
    return _mark(route_id, order_id, 'Перенос')
