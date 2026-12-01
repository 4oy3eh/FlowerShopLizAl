"""Address search, geocoding and travel-time matrix (OpenStreetMap stack).

No API keys are needed:

* **Photon** (komoot) — search-as-you-type suggestions for the address field.
* **Nominatim** — geocoding of free-text addresses typed without picking a
  suggestion.  It also resolves pre-2016 street names still used by
  customers (e.g. "проспект Суворова" → "проспект Незалежності").
* **OSRM** — road travel-time matrix used by the route optimiser.

Every network call degrades gracefully: on failure it logs and returns an
empty result, and callers fall back (straight-line distances, manual order).
"""

import json
import logging
import math
import re
import threading
import time
import urllib.parse
import urllib.request

from config import GEO_BBOX, GEO_CENTER, GEO_CITY

log = logging.getLogger(__name__)

USER_AGENT = 'FlowerShopLizAl/1.0 (+https://github.com/4oy3eh/FlowerShopLizAl)'
PHOTON_URL = 'https://photon.komoot.io/api/'
NOMINATIM_URL = 'https://nominatim.openstreetmap.org/search'
OSRM_URL = 'https://router.project-osrm.org/table/v1/driving/'
HTTP_TIMEOUT = 8

# Average urban speed for the straight-line fallback, and a detour factor
# that turns crow-flies distance into a realistic road distance.
FALLBACK_SPEED_KMH = 30.0
DETOUR_FACTOR = 1.3

_nominatim_lock = threading.Lock()
_nominatim_last_call = 0.0

LatLng = tuple[float, float]


def _get_json(url: str, params: dict) -> object | None:
    """GET a JSON document; log and return ``None`` on any network/parse error.

    Args:
        url: Endpoint URL without query string.
        params: Query parameters.

    Returns:
        Parsed JSON, or ``None`` on failure.
    """
    full_url = f'{url}?{urllib.parse.urlencode(params)}' if params else url
    request = urllib.request.Request(full_url, headers={'User-Agent': USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
            return json.load(response)
    except (OSError, ValueError) as exc:
        log.warning('geo request failed: %s (%s)', url, exc)
        return None


def _photon_label(props: dict) -> str | None:
    """Build a short display label from a Photon feature's properties."""
    name, street, house = props.get('name'), props.get('street'), props.get('housenumber')
    if street and house:
        label = f'{street}, {house}'
        return f'{label} ({name})' if name and name != street else label
    return name


def suggest(query: str, limit: int = 6) -> list[dict]:
    """Return address suggestions for the autocomplete dropdown.

    Results are restricted to the city bounding box and de-duplicated by
    label (OSM splits long streets into several segments).

    Args:
        query: What the operator has typed so far (min 3 chars).
        limit: Maximum number of suggestions.

    Returns:
        ``[{'label': str, 'lat': float, 'lng': float}, …]``.
    """
    query = query.strip()
    if len(query) < 3:
        return []
    data = _get_json(PHOTON_URL, {
        'q': query, 'limit': limit * 2,
        'lat': GEO_CENTER[0], 'lon': GEO_CENTER[1],
        'bbox': ','.join(str(v) for v in GEO_BBOX),
    })
    results, seen = [], set()
    for feature in (data or {}).get('features', []):
        label = _photon_label(feature.get('properties', {}))
        if not label or label in seen:
            continue
        seen.add(label)
        lon, lat = feature['geometry']['coordinates']
        results.append({'label': label, 'lat': lat, 'lng': lon})
    return results[:limit]


def _clean_address(address: str) -> str:
    """Drop apartment/entrance details and parenthesised notes before geocoding."""
    text = re.sub(r'\(.*?\)', ' ', address)
    text = re.split(r',?\s*(кв\.?|квартира|под\.?|подъезд|під\.?|эт\.?|этаж)\s*\d', text)[0]
    return re.sub(r'\s+', ' ', text).strip(' ,')


def _in_bbox(lat: float, lng: float) -> bool:
    """Check that a point lies inside the configured city bounding box."""
    min_lon, min_lat, max_lon, max_lat = GEO_BBOX
    return min_lat <= lat <= max_lat and min_lon <= lng <= max_lon


def _nominatim(query: str) -> LatLng | None:
    """Query Nominatim honouring its 1 request/second usage policy."""
    global _nominatim_last_call
    with _nominatim_lock:
        wait = 1.1 - (time.monotonic() - _nominatim_last_call)
        if wait > 0:
            time.sleep(wait)
        data = _get_json(NOMINATIM_URL, {
            'q': f'{query}, {GEO_CITY}', 'format': 'jsonv2', 'limit': 1,
            'countrycodes': 'ua', 'bounded': 1,
            'viewbox': ','.join(str(v) for v in GEO_BBOX),
        })
        _nominatim_last_call = time.monotonic()
    if not data:
        return None
    return float(data[0]['lat']), float(data[0]['lon'])


def geocode(address: str) -> LatLng | None:
    """Resolve a free-text address to coordinates inside the city.

    Tries Nominatim first (handles old street names), then Photon.

    Args:
        address: Address as typed by the operator.

    Returns:
        ``(lat, lng)`` or ``None`` when nothing plausible was found.
    """
    cleaned = _clean_address(address or '')
    if len(cleaned) < 3:
        return None
    point = _nominatim(cleaned)
    if point is None:
        found = suggest(cleaned, limit=1)
        point = (found[0]['lat'], found[0]['lng']) if found else None
    if point and _in_bbox(*point):
        return point
    return None


def straight_line_seconds(a: LatLng, b: LatLng) -> float:
    """Estimate driving time between two points from great-circle distance.

    Args:
        a: ``(lat, lng)`` of the origin.
        b: ``(lat, lng)`` of the destination.

    Returns:
        Estimated travel time in seconds.
    """
    lat1, lng1, lat2, lng2 = map(math.radians, (*a, *b))
    hav = (math.sin((lat2 - lat1) / 2) ** 2
           + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2)
    km = 2 * 6371.0 * math.asin(math.sqrt(hav)) * DETOUR_FACTOR
    return km / FALLBACK_SPEED_KMH * 3600


def travel_matrix(points: list[LatLng]) -> tuple[list[list[float]], str]:
    """Build an N×N matrix of driving times between points.

    Args:
        points: ``(lat, lng)`` tuples; index 0 is usually the depot.

    Returns:
        Tuple ``(matrix_in_seconds, source)`` where ``source`` is ``'osrm'``
        for real road times or ``'straight-line'`` for the offline fallback.
    """
    if len(points) >= 2:
        coords = ';'.join(f'{lng:.6f},{lat:.6f}' for lat, lng in points)
        data = _get_json(OSRM_URL + coords, {'annotations': 'duration'})
        durations = (data or {}).get('durations')
        if durations and all(v is not None for row in durations for v in row):
            return durations, 'osrm'
    matrix = [[straight_line_seconds(a, b) for b in points] for a in points]
    return matrix, 'straight-line'
