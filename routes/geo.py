"""Address autocomplete endpoint (Flask Blueprint ``geo``).

Endpoints:
    GET /geo/suggest?q=…   — JSON list of address suggestions for the city
"""

from flask import Blueprint, jsonify, request

from services.geo_service import suggest

geo_bp = Blueprint('geo', __name__, url_prefix='/geo')


@geo_bp.route('/suggest')
def suggest_view():
    """Return address suggestions as JSON for the autocomplete dropdown.

    Proxied through the server so the external service sees one consistent
    User-Agent and the browser needs no third-party origins.

    Returns:
        JSON array of ``{"label", "lat", "lng"}`` objects.
    """
    return jsonify(suggest(request.args.get('q', '')))
