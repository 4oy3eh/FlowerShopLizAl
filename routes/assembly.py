"""Batch assembly board (Flask Blueprint ``assembly``).

Endpoints:
    GET  /assembly/                 — board for a delivery date (``?date=``)
    POST /assembly/<id>/done        — HTMX: mark order assembled
    POST /assembly/<id>/undo        — HTMX: undo an accidental tap
"""

from flask import Blueprint, render_template, request

from config import DELIVERY_DATES, SEASON_DATES
from database.db import get_db
from services.assembly_service import TISSUE_LABELS, load_board, load_card
from services.dates import pick_default_date
from services.order_service import mark_assembled, unmark_assembled

assembly_bp = Blueprint('assembly', __name__, url_prefix='/assembly')


@assembly_bp.context_processor
def _inject_labels() -> dict:
    """Expose tissue labels to every assembly template."""
    return {'TISSUE_LABELS': TISSUE_LABELS}


@assembly_bp.route('/', strict_slashes=False)
def board() -> str:
    """Render the assembly board for the selected delivery date.

    Returns:
        Rendered ``assembly/index.html``.
    """
    delivery_date = request.args.get('date') or pick_default_date(SEASON_DATES)
    return render_template(
        'assembly/index.html',
        board=load_board(get_db(), delivery_date),
        delivery_date=delivery_date,
        delivery_dates=DELIVERY_DATES,
    )


def _card_response(order_id: int, error: str | None = None) -> str:
    """Render one card plus an out-of-band refresh of the pick list.

    Args:
        order_id: Order whose card should be re-rendered.
        error: Optional message shown on the card (e.g. a rejected undo).

    Returns:
        HTML fragment for HTMX.
    """
    db = get_db()
    card = load_card(db, order_id)
    if card is None:
        return ''
    date_row = db.execute(
        'SELECT delivery_date FROM orders WHERE id = ?', (order_id,)
    ).fetchone()
    board_data = load_board(db, date_row['delivery_date'])
    return render_template(
        'assembly/_card_response.html', card=card, board=board_data, error=error,
    )


@assembly_bp.route('/<int:order_id>/done', methods=['POST'])
def done(order_id: int) -> str:
    """HTMX: mark an order assembled and return its updated card.

    Args:
        order_id: Primary key of the order.

    Returns:
        HTML fragment (card + OOB pick list).
    """
    try:
        mark_assembled(get_db(), order_id)
    except ValueError as exc:
        return _card_response(order_id, str(exc))
    return _card_response(order_id)


@assembly_bp.route('/<int:order_id>/undo', methods=['POST'])
def undo(order_id: int) -> str:
    """HTMX: return an order to "not assembled" and re-render its card.

    Args:
        order_id: Primary key of the order.

    Returns:
        HTML fragment (card + OOB pick list).
    """
    try:
        unmark_assembled(get_db(), order_id)
    except ValueError as exc:
        return _card_response(order_id, str(exc))
    return _card_response(order_id)
