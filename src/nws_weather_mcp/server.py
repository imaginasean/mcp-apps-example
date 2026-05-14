"""
NWS Weather MCP - Streaming HTTP FastMCP server.

Tools for National Weather Service API with City,State and lat/lon support.
Uses free geocoding (Open-Meteo or Nominatim) when city,state is provided.
"""

from __future__ import annotations

import json
from typing import Any

from fastmcp import FastMCP
from fastmcp.tools.tool import ToolResult

from .compact import (
    compact_alerts,
    compact_forecast,
    compact_forecast_daily,
    compact_forecast_hourly,
    compact_single_alert,
)
from .forecast_ui import (
    FORECAST_DAILY_RESOURCE_URI,
    RESOURCE_MIME_TYPE,
    load_forecast_daily_app_html,
)
from .geocoding import GeocodingProvider, geocode, resolve_to_coords
from .nws import (
    get_alert_by_id as _nws_get_alert_by_id,
    get_alerts_active,
    get_alerts_by_zone,
    get_forecast,
    get_forecast_hourly,
    get_points,
    get_station_observations_latest,
    get_stations,
)

mcp = FastMCP("NWS Weather")


@mcp.resource(
    FORECAST_DAILY_RESOURCE_URI,
    name="7 Day Forecast Chart",
    description="Self-contained MCP App that renders a high/low bar chart for "
    "the NWS daily forecast.",
    mime_type=RESOURCE_MIME_TYPE,
)
def forecast_daily_chart_app() -> str:
    """Serve the vite-bundled MCP App HTML for get_forecast_daily."""
    return load_forecast_daily_app_html()


def _get_points_from_input(
    city_state: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    geocoding_provider: str = "nominatim",
) -> dict[str, Any]:
    """Resolve location to NWS points data. Uses open-source geocoding only."""
    provider = GeocodingProvider(geocoding_provider) if geocoding_provider else GeocodingProvider.NOMINATIM
    lat, lon = resolve_to_coords(city_state, latitude, longitude, provider=provider)
    return get_points(lat, lon)


# ---------------------------------------------------------------------------
# Location / Geocoding
# ---------------------------------------------------------------------------


@mcp.tool()
def geocode_location(
    query: str,
    provider: str = "nominatim",
    country_code: str = "US",
    limit: int = 5,
) -> str:
    """
    Convert a location (e.g. "Chicago, IL" or "Seattle, Washington") to latitude/longitude.

    Use this when you need coordinates for a place name. Both are FREE, open-source, no API key:
    - nominatim: OpenStreetMap Nominatim (default). Worldwide, community-run.
    - open_meteo: Open-Meteo Geocoding (GeoNames). Good for US.

    Args:
        query: Location string (city, state or "City, ST")
        provider: "nominatim" or "open_meteo"
        country_code: ISO 3166-1 alpha-2 (e.g. US)
        limit: Max results (default 5)
    """
    p = GeocodingProvider(provider) if provider in ("open_meteo", "nominatim") else GeocodingProvider.NOMINATIM
    results = geocode(query, provider=p, country_code=country_code, limit=limit)
    return json.dumps({"query": query, "results": results}, indent=2)


# ---------------------------------------------------------------------------
# Point info
# ---------------------------------------------------------------------------


@mcp.tool()
def get_location_info(
    city_state: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    geocoding_provider: str = "nominatim",
) -> str:
    """
    Get NWS grid info for a location: forecast office, grid coords, nearby stations, zones.

    Provide EITHER city_state (e.g. "Chicago, IL") OR latitude and longitude.
    When using city_state, geocoding is done via free APIs (open_meteo or nominatim).

    Args:
        city_state: "City, ST" or "City, State"
        latitude: Latitude (use with longitude)
        longitude: Longitude (use with latitude)
        geocoding_provider: "nominatim" or "open_meteo" when using city_state
    """
    points = _get_points_from_input(city_state, latitude, longitude, geocoding_provider)
    # Simplify output for readability
    out = {
        "location": points.get("properties", {}).get("relativeLocation", {}),
        "gridId": points.get("properties", {}).get("gridId"),
        "gridX": points.get("properties", {}).get("gridX"),
        "gridY": points.get("properties", {}).get("gridY"),
        "forecast": points.get("properties", {}).get("forecast"),
        "forecastHourly": points.get("properties", {}).get("forecastHourly"),
        "observationStations": points.get("properties", {}).get("observationStations"),
        "forecastZone": points.get("properties", {}).get("forecastZone"),
    }
    return json.dumps(out, indent=2)


# ---------------------------------------------------------------------------
# Forecasts
# ---------------------------------------------------------------------------


_FORECAST_DOC = """
Per-period compact shape:
    ultra   -> time (ISO minute + offset), temp, pop, wind, short; hourly adds dewpoint (F), rh
    summary -> ultra + detailedForecast on 7-day only (hourly same as ultra)
    detailed-> summary + icon

Raw NWS metadata (geometry, units, generator timestamps) is omitted.
"""


@mcp.tool(
    output_schema=None,
    meta={
        "ui": {"resourceUri": FORECAST_DAILY_RESOURCE_URI},
        "ui/resourceUri": FORECAST_DAILY_RESOURCE_URI,
    },
)
def get_forecast_7day(
    city_state: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    geocoding_provider: str = "nominatim",
    detail: str = "ultra",
) -> ToolResult:
    """
    Get 7-day weather forecast (12-hour periods) for a location as a compact JSON list.

    Provide EITHER city_state (e.g. "Kansas City, MO") OR latitude and longitude.

    Args:
        city_state: "City, ST" or "City, State"
        latitude: Latitude (use with longitude)
        longitude: Longitude (use with latitude)
        geocoding_provider: "nominatim" or "open_meteo" when using city_state
        detail: "ultra" (default), "summary", or "detailed"
    """ + _FORECAST_DOC
    points = _get_points_from_input(city_state, latitude, longitude, geocoding_provider)
    url = points.get("properties", {}).get("forecast")
    if not url:
        error = {"error": "No forecast URL in points response"}
        return ToolResult(content=json.dumps(error), structured_content=error)
    data = get_forecast(url)
    periods = compact_forecast(data, detail=detail)
    daily = compact_forecast_daily(data)
    structured = {
        "forecast": daily,
        "periods": periods,
        "location": points.get("properties", {}).get("relativeLocation", {}),
        "units": "F",
    }
    return ToolResult(content=json.dumps(periods, indent=2), structured_content=structured)


@mcp.tool(output_schema=None)
def get_forecast_hourly_7day(
    city_state: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    geocoding_provider: str = "nominatim",
    detail: str = "ultra",
    hours: int = 24,
    step: int = 1,
) -> ToolResult:
    """
    Get hourly weather forecast for a location as a compact JSON list.

    Provide EITHER city_state (e.g. "Denver, CO") OR latitude and longitude.

    Args:
        city_state: "City, ST" or "City, State"
        latitude: Latitude (use with longitude)
        longitude: Longitude (use with latitude)
        geocoding_provider: "nominatim" or "open_meteo" when using city_state
        detail: "ultra" (default), "summary", or "detailed"
        hours: Include periods starting from now within this many hours (default 24, max 168).
        step: Keep every Nth hour after filtering: 1, 3, or 6 (invalid values use 1).
    """ + _FORECAST_DOC
    points = _get_points_from_input(city_state, latitude, longitude, geocoding_provider)
    url = points.get("properties", {}).get("forecastHourly")
    if not url:
        error = {"error": "No forecastHourly URL in points response"}
        return ToolResult(content=json.dumps(error), structured_content=error)
    data = get_forecast_hourly(url)
    out = compact_forecast_hourly(data, detail=detail, hours=hours, step=step)
    structured = {
        "periods": out,
        "location": points.get("properties", {}).get("relativeLocation", {}),
        "units": "F",
    }
    return ToolResult(content=json.dumps(out, indent=2), structured_content=structured)


@mcp.tool(
    output_schema=None,
    meta={
        "ui": {"resourceUri": FORECAST_DAILY_RESOURCE_URI},
        "ui/resourceUri": FORECAST_DAILY_RESOURCE_URI,
    },
)
def get_forecast_daily(
    city_state: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    geocoding_provider: str = "nominatim",
) -> ToolResult:
    """
    Collapse the 7-day grid forecast into daily records (hi/lo, day/night conditions).

    Provide EITHER city_state OR latitude and longitude. Uses the same /forecast
    endpoint as get_forecast_7day. Leading \"Tonight\" yields a night-only first row;
    a trailing day with no following night yields day-only fields on the last row.

    Args:
        city_state: "City, ST" or "City, State"
        latitude: Latitude (use with longitude)
        longitude: Longitude (use with latitude)
        geocoding_provider: "nominatim" or "open_meteo" when using city_state
    """
    points = _get_points_from_input(city_state, latitude, longitude, geocoding_provider)
    url = points.get("properties", {}).get("forecast")
    if not url:
        error = {"error": "No forecast URL in points response"}
        return ToolResult(content=json.dumps(error), structured_content=error)
    data = get_forecast(url)
    out = compact_forecast_daily(data)
    structured = {
        "forecast": out,
        "location": points.get("properties", {}).get("relativeLocation", {}),
        "units": "F",
    }
    return ToolResult(content=json.dumps(out, indent=2), structured_content=structured)


# ---------------------------------------------------------------------------
# Alerts
# ---------------------------------------------------------------------------


_ALERTS_DOC_COMMON = """
Output shape (per alert):
    ultra   -> id, event, severity, urgency, areaDesc, expires, headline
    summary -> ultra + certainty, onset, sent, instruction, senderName, status, messageType
    detailed-> summary + description, effective, ends, category, response

Reductions applied automatically:
- Drops geometry, parameters, geocode, affectedZones, references, context metadata.
- Removes alerts superseded by another active alert (via `references`), with
  VTEC-series latest-sent fallback.
- Excludes Test/Draft/Exercise/System status messages.

Timestamps are returned as relative strings in America/New_York
(e.g. "in 3h15m", "25m ago"). Use get_alert_by_id with the `id` field for
full details (description, instruction, parameters, geometry).
"""


def _alerts_response(
    raw: dict[str, Any],
    *,
    detail: str,
    min_severity: str | None,
    urgency: str | None,
    event_types: list[str] | None,
) -> str:
    alerts = compact_alerts(
        raw,
        detail=detail,
        min_severity=min_severity,
        urgency=urgency,
        event_types=event_types,
    )
    return json.dumps(alerts, indent=2)


@mcp.tool()
def get_alerts_by_state(
    state_code: str,
    detail: str = "ultra",
    min_severity: str | None = None,
    urgency: str | None = None,
    event_types: list[str] | None = None,
) -> str:
    """
    Get active weather alerts for a US state, in compact JSON list form.

    Args:
        state_code: Two-letter state code (e.g. KS, CA, TX)
        detail: "ultra" (default), "summary", or "detailed"
        min_severity: Drop alerts below this severity. One of
            "Unknown", "Minor", "Moderate", "Severe", "Extreme".
        urgency: Keep only alerts with this urgency. One of
            "Immediate", "Expected", "Future", "Past", "Unknown".
        event_types: Case-insensitive substrings; keep alerts whose `event`
            contains any of them (e.g. ["Tornado", "Flood"]).
    """ + _ALERTS_DOC_COMMON
    raw = get_alerts_active(area=state_code)
    return _alerts_response(
        raw,
        detail=detail,
        min_severity=min_severity,
        urgency=urgency,
        event_types=event_types,
    )


@mcp.tool()
def get_alerts_for_location(
    city_state: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    geocoding_provider: str = "nominatim",
    detail: str = "ultra",
    min_severity: str | None = None,
    urgency: str | None = None,
    event_types: list[str] | None = None,
) -> str:
    """
    Get active weather alerts for a specific location's forecast zones,
    in compact JSON list form.

    Provide EITHER city_state (e.g. "Miami, FL") OR latitude and longitude.

    Args:
        city_state: "City, ST" or "City, State"
        latitude: Latitude (use with longitude)
        longitude: Longitude (use with latitude)
        geocoding_provider: "nominatim" or "open_meteo" when using city_state
        detail: "ultra" (default), "summary", or "detailed"
        min_severity: Drop alerts below this severity.
        urgency: Keep only alerts with this urgency.
        event_types: Case-insensitive substrings; keep alerts whose `event`
            contains any of them.
    """ + _ALERTS_DOC_COMMON
    points = _get_points_from_input(city_state, latitude, longitude, geocoding_provider)
    props = points.get("properties", {})
    zone_url = props.get("forecastZone", "")
    zone_id = zone_url.split("/")[-1] if zone_url else None
    if not zone_id:
        return json.dumps([])
    raw = get_alerts_by_zone([zone_id])
    return _alerts_response(
        raw,
        detail=detail,
        min_severity=min_severity,
        urgency=urgency,
        event_types=event_types,
    )


@mcp.tool()
def get_alert_by_id(alert_id: str, include_geometry: bool = False) -> str:
    """
    Fetch a single alert in full detail by its ID (URN).

    Use this as a follow-up to get_alerts_by_state / get_alerts_for_location
    when you need the full description, instruction, parameters, or geometry
    for one specific alert from the compact list.

    Args:
        alert_id: The `id` value from a compact alert entry
            (e.g. "urn:oid:2.49.0.1.840.0.abc123...").
        include_geometry: If True, keep the polygon geometry in the response.
            Default False (geometry is the largest field by far).
    """
    raw = _nws_get_alert_by_id(alert_id)
    out = compact_single_alert(raw, include_geometry=include_geometry)
    return json.dumps(out, indent=2)


# ---------------------------------------------------------------------------
# Observations
# ---------------------------------------------------------------------------


@mcp.tool()
def get_latest_observations(
    city_state: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    geocoding_provider: str = "nominatim",
) -> str:
    """
    Get latest weather observations from the nearest station for a location.

    Provide EITHER city_state (e.g. "Phoenix, AZ") OR latitude and longitude.

    Args:
        city_state: "City, ST" or "City, State"
        latitude: Latitude (use with longitude)
        longitude: Longitude (use with latitude)
        geocoding_provider: "nominatim" or "open_meteo" when using city_state
    """
    points = _get_points_from_input(city_state, latitude, longitude, geocoding_provider)
    stations_url = points.get("properties", {}).get("observationStations")
    if not stations_url:
        return json.dumps({"error": "No observation stations URL"})
    stations_data = get_stations(stations_url)
    features = stations_data.get("features", [])
    if not features:
        return json.dumps({"error": "No stations found"})
    # Use first (closest) station
    station_id = features[0].get("properties", {}).get("stationIdentifier")
    if not station_id:
        return json.dumps({"error": "Could not determine station ID"})
    obs = get_station_observations_latest(station_id)
    return json.dumps(obs, indent=2)


@mcp.tool()
def get_station_observations(station_id: str) -> str:
    """
    Get latest observations from a specific NWS station by ID.

    Use get_location_info or get_latest_observations first to discover station IDs.

    Args:
        station_id: NWS station identifier (e.g. KORD, KDEN)
    """
    data = get_station_observations_latest(station_id)
    return json.dumps(data, indent=2)


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------


def main() -> None:
    """Run the MCP server with streaming HTTP transport."""
    import os

    host = os.environ.get("NWS_MCP_HOST", "0.0.0.0")
    port = int(os.environ.get("NWS_MCP_PORT", "9595"))
    mcp.run(transport="http", host=host, port=port)


if __name__ == "__main__":
    main()
