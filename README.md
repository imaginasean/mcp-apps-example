# NWS Weather MCP

Streaming HTTP MCP server for the [National Weather Service API](https://www.weather.gov/documentation/services-web-api). Supports **City,State** and **lat/lon** inputs for weather forecasts, alerts, and observations.

## Features

- **7-day forecast** (12-hour periods)
- **Hourly forecast** (7 days)
- **Active weather alerts** (by state or location)
- **Latest observations** from nearest station
- **Location-aware**: Use `"Chicago, IL"` or `39.7456,-97.0892`

All geocoding uses **FREE** providers—no API keys required.

## Installation

```bash
pip install -e .
# or
uv pip install -e .
```

## Run the server

```bash
# Streaming HTTP on port 9595
fastmcp run server.py:mcp --transport http --port 9595
# or
python server.py
```

Connect your MCP client to `http://127.0.0.1:9595/mcp` (Streamable HTTP transport).

Environment variables:

- `NWS_MCP_HOST` (default `0.0.0.0`)
- `NWS_MCP_PORT` (default `9595`)

## Run with Docker (always up)

The included `Dockerfile` and `docker-compose.yml` run the server with `restart: always` so it stays up through reboots and crashes.

```bash
# Build and start in the background
docker compose up -d --build

# View logs
docker compose logs -f

# Stop
docker compose down
```

The server listens on `http://127.0.0.1:9595/mcp` on the host.

Without Compose:

```bash
docker build -t nws-weather-mcp-2 .
docker run -d --name nws-weather-mcp-2 --restart always -p 9595:9595 nws-weather-mcp-2
```

## Tools

Forecasts and alerts return **compact JSON lists** (small payloads). Use `detail` (`ultra` / `summary` / `detailed`) where supported; hourly defaults to the next **24 hours** with optional `hours` (max 168) and `step` (1, 3, or 6). Use `get_alert_by_id` for full text on a single alert.

| Tool                       | City,State | Lat/Lon | Description                                        |
| -------------------------- | ---------- | ------- | -------------------------------------------------- |
| `geocode_location`         | ✓          | —       | Convert place name to coordinates                  |
| `get_location_info`        | ✓          | ✓       | NWS grid info, stations, zones                     |
| `get_forecast_7day`        | ✓          | ✓       | 7-day forecast (12h periods), compact list         |
| `get_forecast_hourly_7day` | ✓          | ✓       | Hourly forecast, compact list (`hours`, `step`)    |
| `get_forecast_daily`       | ✓          | ✓       | Daily hi/lo + day/night summary from grid forecast |
| `get_alerts_by_state`      | —          | —       | Active alerts for a state (e.g. KS), compact list  |
| `get_alerts_for_location`  | ✓          | ✓       | Alerts for a location's zones, compact list        |
| `get_alert_by_id`          | —          | —       | Full single-alert payload by ID                    |
| `get_latest_observations`  | ✓          | ✓       | Latest obs from nearest station                    |
| `get_station_observations` | —          | —       | Latest obs by station ID (e.g. KORD)               |

## Geocoding options (City,State → lat/lon)

When you use **City,State**, the server uses a **free** geocoding provider. No paid APIs or tokens.

### 1. Open-Meteo (default)

- **URL**: https://geocoding-api.open-meteo.com/v1/search
- **Data**: GeoNames
- **Cost**: Free, no API key
- **Good for**: US cities, worldwide

Set `geocoding_provider="open_meteo"` in tools (default).

### 2. Nominatim (OpenStreetMap)

- **URL**: https://nominatim.openstreetmap.org/search
- **Data**: OpenStreetMap
- **Cost**: Free, no API key
- **Usage policy**: [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/) — 1 req/sec, include User-Agent

Set `geocoding_provider="nominatim"` in tools.

### Alternatives (not included)

- **Geocodio**: Free 2,500/day with account + API key
- **BigDataCloud**: Free client-side reverse geocoding (coordinates → address), not forward
- **OpenCage / Google / others**: Require API keys or paid plans

## NWS API

Data comes from [api.weather.gov](https://api.weather.gov). Free, no authentication (User-Agent required per NWS policy).

## Example

```python
# Get forecast for Kansas City
get_forecast_7day(city_state="Kansas City, MO")

# Or by coordinates
get_forecast_7day(latitude=39.0997, longitude=-94.5786)

# Alerts for a state
get_alerts_by_state(state_code="KS")

# Alerts for a city
get_alerts_for_location(city_state="Miami, FL")
```
