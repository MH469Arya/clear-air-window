"""Ingest Lambda — run by an EventBridge schedule every 15 minutes.

For each ground, finds PM2.5 stations within 25 km and stores their latest
reading. PROVIDER=openaq (default) uses the OpenAQ v3 API with the key in the
OPENAQ_API_KEY env var; PROVIDER=mock writes sample data so the whole stack
can be demoed without a key.
"""
import json
import logging
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import store
from scoring import DEFAULT_PROFILE, local_hour

log = logging.getLogger()
log.setLevel(logging.INFO)

OPENAQ = "https://api.openaq.org/v3"
PM25_PARAMETER_ID = 2  # OpenAQ parameter id for pm25
RADIUS_M = 25000       # OpenAQ's maximum search radius


def _get(path, **params):
    url = f"{OPENAQ}{path}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"X-API-Key": os.environ["OPENAQ_API_KEY"]})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def openaq_readings(ground):
    """Yield (station_id, name, lat, lon, iso_time, pm25) near one ground."""
    locs = _get("/locations", coordinates=f"{ground['lat']},{ground['lon']}",
                radius=RADIUS_M, parameters_id=PM25_PARAMETER_ID, limit=20)
    for loc in locs.get("results", []):
        pm_sensors = {s["id"] for s in loc.get("sensors", [])
                      if s.get("parameter", {}).get("id") == PM25_PARAMETER_ID}
        if not pm_sensors:
            continue
        latest = _get(f"/locations/{loc['id']}/latest")
        for m in latest.get("results", []):
            if m.get("sensorsId") in pm_sensors and m.get("value") is not None:
                ts = m["datetime"]["utc"]
                yield (f"openaq-{loc['id']}", loc.get("name") or f"OpenAQ {loc['id']}",
                       loc["coordinates"]["latitude"], loc["coordinates"]["longitude"],
                       ts, float(m["value"]))
                break


def mock_readings(_ground):
    """Two sample stations: one beside the main ground reporting every 15 min,
    one far away that has been silent for hours."""
    # Values follow the winter smog curve by local hour, so the nightly
    # learn_profile job learns a realistic shape instead of a flat line.
    tz = int(os.environ.get("TZ_OFFSET_MIN", "330"))
    curve = lambda t, base: round(base * DEFAULT_PROFILE[local_hour(t, tz)], 1)
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    fresh = now - timedelta(minutes=now.minute % 15)
    stale = now - timedelta(hours=4, minutes=10)
    yield ("mock-campus", "Campus monitor (sample)", 19.2360, 72.9810,
           fresh.isoformat().replace("+00:00", "Z"), curve(fresh, 110.0))
    yield ("mock-far", "City station (sample)", 19.1960, 73.0300,
           stale.isoformat().replace("+00:00", "Z"), curve(stale, 108.0))


def handler(event, context):
    provider = os.environ.get("PROVIDER", "openaq")
    fetch = mock_readings if provider == "mock" else openaq_readings
    seen, stored = set(), 0
    for g in store.grounds():
        try:
            for sid, name, lat, lon, ts, val in fetch(g):
                if sid not in seen:
                    store.upsert_station_meta(sid, name, lat, lon, provider)
                    seen.add(sid)
                stored += store.record_reading(sid, ts, val)
        except Exception:  # one bad ground/API hiccup shouldn't stop the rest
            log.exception("ingest failed for ground %s", g["id"])
    log.info("stations=%d new_readings=%d", len(seen), stored)
    return {"stations": len(seen), "new_readings": stored}
