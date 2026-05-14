"""
National Weather Service API client.

https://api.weather.gov
All endpoints require User-Agent header per NWS policy.
"""

from __future__ import annotations

from typing import Any

import httpx

NWS_BASE = "https://api.weather.gov"
USER_AGENT = "nws-weather-mcp-2/0.1.0 (https://github.com/nws-weather-mcp-2; weather data)"


def _headers() -> dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "application/geo+json, application/json",
    }


def get_points(lat: float, lon: float) -> dict[str, Any]:
    """
    Get grid info for a point. Returns forecast URLs, stations, zones, etc.
    https://api.weather.gov/points/{lat},{lon}
    NWS expects 4 decimal places; using more causes 301 redirects.
    """
    lat_4 = round(float(lat), 4)
    lon_4 = round(float(lon), 4)
    url = f"{NWS_BASE}/points/{lat_4},{lon_4}"
    with httpx.Client(timeout=15.0, headers=_headers()) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return resp.json()


def get_forecast(forecast_url: str) -> dict[str, Any]:
    """Fetch 7-day forecast (12h periods) from gridpoints forecast URL."""
    with httpx.Client(timeout=15.0, headers=_headers()) as client:
        resp = client.get(forecast_url)
        resp.raise_for_status()
        return resp.json()


def get_forecast_hourly(forecast_hourly_url: str) -> dict[str, Any]:
    """Fetch hourly forecast from gridpoints forecastHourly URL."""
    with httpx.Client(timeout=15.0, headers=_headers()) as client:
        resp = client.get(forecast_hourly_url)
        resp.raise_for_status()
        return resp.json()


def get_stations(stations_url: str) -> dict[str, Any]:
    """Get observation stations for a gridpoint."""
    with httpx.Client(timeout=15.0, headers=_headers()) as client:
        resp = client.get(stations_url)
        resp.raise_for_status()
        return resp.json()


def get_station_observations_latest(station_id: str) -> dict[str, Any]:
    """Get latest observations for a station."""
    url = f"{NWS_BASE}/stations/{station_id}/observations/latest"
    with httpx.Client(timeout=15.0, headers=_headers()) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return resp.json()


def get_alerts_active(area: str | None = None) -> dict[str, Any]:
    """
    Get active weather alerts.
    area: State code (e.g. KS, CA) or other area filter.
    """
    url = f"{NWS_BASE}/alerts/active"
    params = {}
    if area:
        params["area"] = area
    with httpx.Client(timeout=15.0, headers=_headers()) as client:
        resp = client.get(url, params=params or None)
        resp.raise_for_status()
        return resp.json()


def get_alerts_by_zone(zone_ids: list[str]) -> dict[str, Any]:
    """
    Get active alerts for specific zone IDs (from points response).
    https://api.weather.gov/alerts/active?zone=...
    """
    url = f"{NWS_BASE}/alerts/active"
    params = [("zone", z) for z in zone_ids]
    with httpx.Client(timeout=15.0, headers=_headers()) as client:
        resp = client.get(url, params=params)
        resp.raise_for_status()
        return resp.json()


def get_zone_forecast(zone_url: str) -> dict[str, Any]:
    """Get zone forecast from zones API."""
    with httpx.Client(timeout=15.0, headers=_headers()) as client:
        resp = client.get(zone_url)
        resp.raise_for_status()
        return resp.json()


def get_alert_by_id(alert_id: str) -> dict[str, Any]:
    """
    Fetch a single alert by its ID (URN like 'urn:oid:2.49.0.1.840.0.<hash>').
    https://api.weather.gov/alerts/{id}
    """
    url = f"{NWS_BASE}/alerts/{alert_id}"
    with httpx.Client(timeout=15.0, headers=_headers()) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return resp.json()
