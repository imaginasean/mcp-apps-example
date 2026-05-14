"""
Free geocoding providers for City,State -> lat/lon conversion.

All providers are FREE and require NO API keys/tokens:
- open_meteo: Open-Meteo Geocoding API (GeoNames data)
- nominatim: OpenStreetMap Nominatim (community-run)
"""

from __future__ import annotations

from enum import Enum
from typing import Any

import httpx

USER_AGENT = "nws-weather-mcp-2/0.1.0 (https://github.com/nws-weather-mcp-2; weather data)"


class GeocodingProvider(str, Enum):
    """Supported free geocoding providers."""

    OPEN_METEO = "open_meteo"
    NOMINATIM = "nominatim"


def geocode_open_meteo(query: str, *, country_code: str = "US", limit: int = 5) -> list[dict[str, Any]]:
    """
    Geocode using Open-Meteo (free, no API key).
    https://geocoding-api.open-meteo.com/v1/search
    Uses GeoNames data. Good for US cities.
    """
    url = "https://geocoding-api.open-meteo.com/v1/search"
    params = {"name": query, "count": limit, "format": "json", "language": "en"}
    if country_code:
        params["country_code"] = country_code

    with httpx.Client(timeout=10.0) as client:
        resp = client.get(url, params=params)
        resp.raise_for_status()
        data = resp.json()

    results = []
    for r in data.get("results", []):
        results.append(
            {
                "lat": r["latitude"],
                "lon": r["longitude"],
                "name": r.get("name", ""),
                "admin1": r.get("admin1", ""),  # state
                "country": r.get("country", ""),
                "country_code": r.get("country_code", ""),
            }
        )
    return results


def geocode_nominatim(
    query: str,
    *,
    country_code: str = "us",
    limit: int = 5,
    email: str | None = None,
) -> list[dict[str, Any]]:
    """
    Geocode using Nominatim/OpenStreetMap (free, no API key).
    https://nominatim.openstreetmap.org/search
    Requires respectful User-Agent. For heavy use, include email in requests.
    Usage policy: https://operations.osmfoundation.org/policies/nominatim/
    """
    url = "https://nominatim.openstreetmap.org/search"
    params = {
        "q": query,
        "format": "json",
        "limit": limit,
        "addressdetails": 1,
    }
    if country_code:
        params["countrycodes"] = country_code

    headers = {
        "User-Agent": USER_AGENT,
    }
    if email:
        headers["User-Agent"] = f"{USER_AGENT} ({email})"

    with httpx.Client(timeout=10.0) as client:
        resp = client.get(url, params=params, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    results = []
    for r in data if isinstance(data, list) else []:
        addr = r.get("address", {}) or {}
        results.append(
            {
                "lat": float(r["lat"]),
                "lon": float(r["lon"]),
                "name": r.get("name") or addr.get("city") or addr.get("town") or addr.get("village") or "",
                "admin1": addr.get("state", ""),
                "country": addr.get("country", ""),
                "country_code": addr.get("country_code", "").upper(),
            }
        )
    return results


def geocode(
    query: str,
    *,
    provider: GeocodingProvider = GeocodingProvider.OPEN_METEO,
    country_code: str = "US",
    limit: int = 5,
    email: str | None = None,
) -> list[dict[str, Any]]:
    """
    Geocode a location (e.g. "Chicago, IL" or "Seattle, Washington") to lat/lon.

    Args:
        query: Location string (city, state or "City, ST")
        provider: open_meteo (default) or nominatim
        country_code: ISO 3166-1 alpha-2 (e.g. US)
        limit: Max results to return
        email: For Nominatim only - improves compliance with usage policy

    Returns:
        List of {lat, lon, name, admin1, country, country_code}
    """
    cc = country_code.upper() if provider == GeocodingProvider.OPEN_METEO else country_code.lower()
    if provider == GeocodingProvider.OPEN_METEO:
        return geocode_open_meteo(query, country_code=cc, limit=limit)
    return geocode_nominatim(query, country_code=cc, limit=limit, email=email)


def _round_coords(lat: float, lon: float) -> tuple[float, float]:
    """Round coordinates to NWS-safe precision (4 decimals; more causes 301 redirects)."""
    return (
        round(float(lat), NWS_COORD_DECIMALS),
        round(float(lon), NWS_COORD_DECIMALS),
    )


def _expand_state_abbrev(query: str) -> str | None:
    """
    If query is "City, ST" (2-letter US state), return "City, State".
    Otherwise return None.
    """
    parts = [p.strip() for p in query.rsplit(",", 1)]
    if len(parts) != 2:
        return None
    city, abbrev = parts[0], parts[1].upper()
    if len(abbrev) != 2:
        return None
    full = US_STATE_ABBREV.get(abbrev)
    if full:
        return f"{city}, {full}"
    return None


def resolve_to_coords(
    city_state: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    *,
    provider: GeocodingProvider = GeocodingProvider.NOMINATIM,
) -> tuple[float, float]:
    """
    Resolve either city,state or lat,lon to (latitude, longitude).

    Uses only open-source geocoding (Nominatim/OSM or Open-Meteo/GeoNames).
    Falls back to the other provider if the primary returns no results.
    Expands US state abbreviations (e.g. "Dublin, OH" -> "Dublin, Ohio") when needed.

    Returns coords rounded to 4 decimal places (NWS API requirement; more causes 301).

    Raises:
        ValueError: If neither valid input is provided or geocoding fails.
    """
    if latitude is not None and longitude is not None:
        return _round_coords(latitude, longitude)
    if not city_state or not city_state.strip():
        raise ValueError(
            "Provide either (city_state) e.g. 'Chicago, IL' or (latitude, longitude) coordinates."
        )
    query = city_state.strip()
    queries_to_try = [query]
    if expanded := _expand_state_abbrev(query):
        queries_to_try.append(expanded)
    for q in queries_to_try:
        for p in (provider, _other_provider(provider)):
            results = geocode(q, provider=p, limit=1)
            if results:
                r = results[0]
                return _round_coords(r["lat"], r["lon"])
    raise ValueError(f"Could not find coordinates for: {city_state}")


def _other_provider(provider: GeocodingProvider) -> GeocodingProvider:
    """Return the other open-source provider for fallback."""
    return (
        GeocodingProvider.NOMINATIM
        if provider == GeocodingProvider.OPEN_METEO
        else GeocodingProvider.OPEN_METEO
    )


# NWS API expects max 4 decimal places; more causes 301 redirects.
NWS_COORD_DECIMALS = 4

US_STATE_ABBREV: dict[str, str] = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut",
    "DE": "Delaware", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii",
    "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa",
    "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine",
    "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska",
    "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
    "NY": "New York", "NC": "North Carolina", "ND": "North Dakota",
    "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia",
}
