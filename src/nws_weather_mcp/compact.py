"""
Compaction helpers for NWS API responses.

Alerts (/alerts/active): drops geometry, parameters, geocode, affectedZones,
references, context metadata; dedupes superseded alerts; optional filters;
relative ET timestamps; ultra/summary/detailed.

Forecasts (/forecast, /forecastHourly): drops GeoJSON/context/units noise;
flattens PoP/dewpoint/RH; ISO minute timestamps; hourly window + step;
daily hi/lo rollup; ultra/summary/detailed.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Iterable
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")

SEVERITY_ORDER = {
    "Unknown": 0,
    "Minor": 1,
    "Moderate": 2,
    "Severe": 3,
    "Extreme": 4,
}

DROP_STATUS = {"Test", "Draft", "Exercise", "System"}

DETAIL_LEVELS = ("ultra", "summary", "detailed")


# ---------------------------------------------------------------------------
# Time formatting
# ---------------------------------------------------------------------------


def _parse_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def relative_et(iso: str | None, now: datetime | None = None) -> str | None:
    """Return a compact relative time string computed in America/New_York.

    Examples: 'in 3h15m', '25m ago', 'now', 'in 2d4h'.
    """
    dt = _parse_iso(iso)
    if dt is None:
        return None
    if now is None:
        now = datetime.now(ET)
    delta = dt - now
    secs = int(delta.total_seconds())
    past = secs < 0
    secs = abs(secs)
    if secs < 30:
        return "now"
    if secs < 3600:
        unit = f"{secs // 60}m"
    elif secs < 86400:
        h = secs // 3600
        m = (secs % 3600) // 60
        unit = f"{h}h{m}m" if m else f"{h}h"
    else:
        d = secs // 86400
        h = (secs % 86400) // 3600
        unit = f"{d}d{h}h" if h else f"{d}d"
    return f"{unit} ago" if past else f"in {unit}"


# ---------------------------------------------------------------------------
# VTEC parsing (fallback dedup key)
# ---------------------------------------------------------------------------


def parse_vtec(vtec: str) -> tuple[str, str, str, str] | None:
    """
    Parse a P-VTEC string and return (office, phenomena, significance, etn).

    Format: /K.AAA.CCCC.PP.S.NNNN.yymmddThhmmZ-yymmddThhmmZ/
    Example: /O.NEW.KTOP.SV.W.0123.260417T2100Z-260417T2200Z/
    """
    if not vtec or not isinstance(vtec, str):
        return None
    s = vtec.strip().strip("/")
    parts = s.split(".")
    if len(parts) < 6:
        return None
    _k, _action, office, phenom, sig, etn = parts[:6]
    return (office, phenom, sig, etn)


def _vtec_series_key(props: dict[str, Any]) -> tuple[str, str, str, str] | None:
    vtec_list = (props.get("parameters") or {}).get("VTEC") or []
    for v in vtec_list:
        k = parse_vtec(v)
        if k:
            return k
    return None


# ---------------------------------------------------------------------------
# Dedup
# ---------------------------------------------------------------------------


def _collect_referenced_ids(features: list[dict[str, Any]]) -> set[str]:
    """Every id listed in any feature's `references` is superseded."""
    referenced: set[str] = set()
    for f in features:
        for ref in (f.get("properties") or {}).get("references") or []:
            rid = ref.get("@id") or ref.get("identifier")
            if rid:
                referenced.add(rid)
    return referenced


def dedup_features(features: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Keep only the latest alert per event chain.

    1. Drop any alert whose id appears in another alert's `references`.
    2. Among survivors, if any still share a VTEC series key, keep the one
       with the newest `sent` timestamp.
    """
    referenced = _collect_referenced_ids(features)
    survivors = [f for f in features if (f.get("properties") or {}).get("id") not in referenced]

    best_by_series: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    keyless: list[dict[str, Any]] = []
    for f in survivors:
        props = f.get("properties") or {}
        key = _vtec_series_key(props)
        if key is None:
            keyless.append(f)
            continue
        cur = best_by_series.get(key)
        if cur is None:
            best_by_series[key] = f
            continue
        cur_sent = _parse_iso((cur.get("properties") or {}).get("sent")) or datetime.min.replace(tzinfo=timezone.utc)
        new_sent = _parse_iso(props.get("sent")) or datetime.min.replace(tzinfo=timezone.utc)
        if new_sent > cur_sent:
            best_by_series[key] = f

    return keyless + list(best_by_series.values())


# ---------------------------------------------------------------------------
# Filtering
# ---------------------------------------------------------------------------


def _severity_at_least(sev: str | None, minimum: str) -> bool:
    return SEVERITY_ORDER.get(sev or "Unknown", 0) >= SEVERITY_ORDER.get(minimum, 0)


def filter_features(
    features: Iterable[dict[str, Any]],
    *,
    min_severity: str | None = None,
    urgency: str | None = None,
    event_types: list[str] | None = None,
    exclude_test: bool = True,
) -> list[dict[str, Any]]:
    event_needles = [e.lower() for e in event_types] if event_types else None
    out: list[dict[str, Any]] = []
    for f in features:
        p = f.get("properties") or {}
        if exclude_test and (p.get("status") in DROP_STATUS):
            continue
        if min_severity and not _severity_at_least(p.get("severity"), min_severity):
            continue
        if urgency and (p.get("urgency") or "").lower() != urgency.lower():
            continue
        if event_needles:
            event = (p.get("event") or "").lower()
            if not any(needle in event for needle in event_needles):
                continue
        out.append(f)
    return out


# ---------------------------------------------------------------------------
# Per-alert compaction
# ---------------------------------------------------------------------------


def _compact_feature(f: dict[str, Any], detail: str, now: datetime) -> dict[str, Any]:
    p = f.get("properties") or {}
    base: dict[str, Any] = {
        "id": p.get("id"),
        "event": p.get("event"),
        "severity": p.get("severity"),
        "urgency": p.get("urgency"),
        "areaDesc": p.get("areaDesc"),
        "expires": relative_et(p.get("expires") or p.get("ends"), now=now),
        "headline": p.get("headline"),
    }
    if detail == "ultra":
        return {k: v for k, v in base.items() if v is not None}

    base.update(
        {
            "certainty": p.get("certainty"),
            "onset": relative_et(p.get("onset") or p.get("effective"), now=now),
            "sent": relative_et(p.get("sent"), now=now),
            "instruction": p.get("instruction"),
            "senderName": p.get("senderName"),
            "status": p.get("status"),
            "messageType": p.get("messageType"),
        }
    )
    if detail == "summary":
        return {k: v for k, v in base.items() if v is not None}

    base.update(
        {
            "description": p.get("description"),
            "effective": relative_et(p.get("effective"), now=now),
            "ends": relative_et(p.get("ends"), now=now),
            "category": p.get("category"),
            "response": p.get("response"),
        }
    )
    return {k: v for k, v in base.items() if v is not None}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def compact_alerts(
    raw: dict[str, Any],
    *,
    detail: str = "ultra",
    min_severity: str | None = None,
    urgency: str | None = None,
    event_types: list[str] | None = None,
) -> list[dict[str, Any]]:
    """
    Take a raw NWS FeatureCollection from /alerts/active and return a compact
    JSON-serializable list of alerts.
    """
    if detail not in DETAIL_LEVELS:
        detail = "ultra"
    features = raw.get("features") or []
    features = dedup_features(features)
    features = filter_features(
        features,
        min_severity=min_severity,
        urgency=urgency,
        event_types=event_types,
        exclude_test=True,
    )

    now = datetime.now(ET)

    def _sort_key(f: dict[str, Any]) -> tuple[int, str]:
        p = f.get("properties") or {}
        sev = -SEVERITY_ORDER.get(p.get("severity") or "Unknown", 0)
        sent = p.get("sent") or ""
        return (sev, sent)

    features.sort(key=_sort_key)
    return [_compact_feature(f, detail, now) for f in features]


def compact_single_alert(raw: dict[str, Any], *, include_geometry: bool = False) -> dict[str, Any]:
    """
    Compact a single-alert response from /alerts/{id}.

    Keeps full text fields (description, instruction, parameters) but strips
    @context and optionally geometry. Use this for the 'fetch one alert in full'
    follow-up after the compact listing tools.
    """
    out = {k: v for k, v in raw.items() if k != "@context"}
    if not include_geometry:
        out.pop("geometry", None)
    return out


# ---------------------------------------------------------------------------
# Forecast: shared helpers
# ---------------------------------------------------------------------------


def iso_short(iso: str | None) -> str | None:
    """Strip seconds from ISO 8601; keep offset. E.g. ...T23:00:00-05:00 -> ...T23:00-05:00."""
    if not iso:
        return None
    dt = _parse_iso(iso.replace("Z", "+00:00"))
    if dt is None:
        return None
    return dt.isoformat(timespec="minutes")


def _flat_unit(obj: Any) -> int | float | None:
    if obj is None or not isinstance(obj, dict):
        return None
    v = obj.get("value")
    return v


def _c_to_f(c: float | int | None) -> int | None:
    if c is None:
        return None
    return int(round(float(c) * 9 / 5 + 32))


def _wind_combined(period: dict[str, Any]) -> str | None:
    ws = period.get("windSpeed")
    wd = period.get("windDirection")
    if not ws:
        return None
    if wd:
        return f"{ws} {wd}"
    return str(ws)


def _normalize_detail(detail: str) -> str:
    return detail if detail in DETAIL_LEVELS else "ultra"


def _compact_period(period: dict[str, Any], detail: str, *, is_hourly: bool) -> dict[str, Any]:
    """Single forecast period; ultra/summary/detailed."""
    detail = _normalize_detail(detail)
    pop = _flat_unit(period.get("probabilityOfPrecipitation"))
    out: dict[str, Any] = {
        "time": iso_short(period.get("startTime")),
        "temp": period.get("temperature"),
        "pop": pop,
        "wind": _wind_combined(period),
        "short": period.get("shortForecast"),
    }
    if is_hourly:
        dp_c = _flat_unit(period.get("dewpoint"))
        out["dewpoint"] = _c_to_f(dp_c) if dp_c is not None else None
        rh = _flat_unit(period.get("relativeHumidity"))
        out["rh"] = int(rh) if rh is not None else None
    else:
        name = period.get("name") or ""
        if name:
            out["name"] = name

    out = {k: v for k, v in out.items() if v is not None}

    if detail in ("summary", "detailed") and not is_hourly:
        df = period.get("detailedForecast")
        if df:
            out["detailedForecast"] = df

    if detail == "detailed":
        icon = period.get("icon")
        if icon:
            out["icon"] = icon

    return out


def compact_forecast(raw: dict[str, Any], *, detail: str = "ultra") -> list[dict[str, Any]]:
    """Compact gridpoints /forecast (12h periods)."""
    detail = _normalize_detail(detail)
    periods = (raw.get("properties") or {}).get("periods") or []
    return [_compact_period(p, detail, is_hourly=False) for p in periods]


def _clamp_step(step: int) -> int:
    return step if step in (1, 3, 6) else 1


def compact_forecast_hourly(
    raw: dict[str, Any],
    *,
    detail: str = "ultra",
    hours: int = 24,
    step: int = 1,
) -> list[dict[str, Any]]:
    """Compact gridpoints /forecastHourly with time window and step downsampling."""
    detail = _normalize_detail(detail)
    step = _clamp_step(step)
    periods = (raw.get("properties") or {}).get("periods") or []
    now = datetime.now(timezone.utc)
    end = now + timedelta(hours=max(1, min(hours, 168)))
    future: list[dict[str, Any]] = []
    for p in periods:
        st = _parse_iso(p.get("startTime"))
        if st is None:
            continue
        if st < now:
            continue
        if st >= end:
            continue
        future.append(p)
    sampled = future[::step]
    return [_compact_period(p, detail, is_hourly=True) for p in sampled]


def _local_date_and_weekday(iso: str | None) -> tuple[str, str] | None:
    """Return (YYYY-MM-DD, weekday name) in the timestamp's local offset."""
    dt = _parse_iso(iso)
    if dt is None:
        return None
    return (dt.date().isoformat(), dt.strftime("%A"))


def compact_forecast_daily(raw: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Collapse /forecast periods (day/night alternating) into up to 7 daily records.
    """
    periods = (raw.get("properties") or {}).get("periods") or []
    out: list[dict[str, Any]] = []
    i = 0
    while i < len(periods):
        p = periods[i]
        is_day = bool(p.get("isDaytime"))
        if is_day:
            day = p
            night = periods[i + 1] if i + 1 < len(periods) and not periods[i + 1].get("isDaytime") else None
            info = _local_date_and_weekday(day.get("startTime"))
            if not info:
                i += 1
                continue
            date_s, day_name = info
            rec: dict[str, Any] = {
                "date": date_s,
                "day_name": day_name,
                "hi": day.get("temperature"),
                "day_short": day.get("shortForecast"),
                "pop_day": _flat_unit(day.get("probabilityOfPrecipitation")),
                "wind_day": _wind_combined(day),
            }
            if night is not None:
                rec["lo"] = night.get("temperature")
                rec["night_short"] = night.get("shortForecast")
                rec["pop_night"] = _flat_unit(night.get("probabilityOfPrecipitation"))
                rec["wind_night"] = _wind_combined(night)
                i += 2
            else:
                i += 1
            out.append({k: v for k, v in rec.items() if v is not None})
        else:
            # Night-only (e.g. leading "Tonight") or orphan night
            night = p
            info = _local_date_and_weekday(night.get("startTime"))
            if not info:
                i += 1
                continue
            date_s, _ = info
            rec = {
                "date": date_s,
                "lo": night.get("temperature"),
                "night_short": night.get("shortForecast"),
                "pop_night": _flat_unit(night.get("probabilityOfPrecipitation")),
                "wind_night": _wind_combined(night),
            }
            out.append({k: v for k, v in rec.items() if v is not None})
            i += 1
    return out
