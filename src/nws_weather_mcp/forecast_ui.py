"""HTML resources for the NWS Weather MCP App."""

from __future__ import annotations

from pathlib import Path

FORECAST_DAILY_RESOURCE_URI = "ui://nws-weather/forecast-daily.html"
RESOURCE_MIME_TYPE = "text/html;profile=mcp-app"

_BUILT_HTML_PATH = (
    Path(__file__).resolve().parents[2] / "web" / "dist" / "forecast-daily.html"
)


def load_forecast_daily_app_html() -> str:
    """Read the vite-bundled MCP App HTML.

    The HTML is produced by `web/` (vite + vite-plugin-singlefile) so the
    @modelcontextprotocol/ext-apps SDK and our app code are inlined into a
    single document, satisfying the MCP Apps sandbox CSP that disallows
    external resources.
    """
    if not _BUILT_HTML_PATH.is_file():
        raise FileNotFoundError(
            "Forecast App bundle missing at "
            f"{_BUILT_HTML_PATH}. Run `npm install && npm run build` in the "
            "`web/` directory before starting the MCP server."
        )
    return _BUILT_HTML_PATH.read_text(encoding="utf-8")
