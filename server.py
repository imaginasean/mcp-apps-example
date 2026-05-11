#!/usr/bin/env python3
"""
Entry point for NWS Weather MCP server.

Run with: fastmcp run server.py:mcp --transport http --port 7412
Or: python server.py
"""

import sys
from pathlib import Path

# Ensure src is on path so nws_weather_mcp is importable when run directly
_root = Path(__file__).resolve().parent
_src = _root / "src"
if _src.exists() and str(_src) not in sys.path:
    sys.path.insert(0, str(_src))

from nws_weather_mcp.server import main, mcp  # noqa: E402

if __name__ == "__main__":
    main()
