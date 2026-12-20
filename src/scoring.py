"""Clear Air Window — scoring core.

The hard part: one ground has a monitor next door reporting every 15 min,
another only has a station 7 km away that last reported 4 hours ago.
Treating both numbers as equally true would be wrong, so every reading is
turned into an *estimate with an error bar*:

  1. Time-shift: a stale reading is moved to the target hour using the
     station's diurnal profile (winter smog peaks at dawn, dips mid-afternoon),
     so a 6 a.m. reading is not mistaken for the noon air.
  2. Uncertainty: relative error grows with distance, reading age and how far
     ahead we are forecasting.
  3. Combine: stations are merged by inverse-variance weighting, so a fresh,
     close station dominates and a distant one only nudges.
  4. Decide cautiously: options are ranked by the plausible-worst value
     (estimate + 1 sigma), so an uncertain ground has to be clearly better
     to win, not just look better.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

# Typical winter diurnal shape for PM2.5 in Indian cities (local hours 0..23).
# Only ratios matter. Replaced per station by the learned profile once there is
# enough history (see profile.py).
DEFAULT_PROFILE = [
    1.25, 1.28, 1.30, 1.30, 1.30, 1.32, 1.35, 1.38, 1.30, 1.10, 0.90, 0.75,
    0.65, 0.60, 0.58, 0.60, 0.68, 0.82, 0.98, 1.10, 1.18, 1.22, 1.24, 1.25,
]

MAX_RADIUS_KM = 25.0      # ignore stations further than this
MAX_AGE_H = 12.0          # ignore readings older than this
REL_ERR_BASE = 0.10       # sensor + micro-siting error, even right next door
REL_ERR_PER_KM = 0.03     # spatial error per km of distance
REL_ERR_PER_AGE_H = 0.06  # error per hour since the station last reported
REL_ERR_PER_LEAD_H = 0.03 # error per hour we forecast ahead...
REL_ERR_LEAD_CAP = 0.45   # ...capped: beyond ~15 h the diurnal shape dominates
MIN_SIGMA = 3.0           # µg/m³ floor
SHARED_ERROR_FLOOR = 0.7  # stations share regional error; don't over-shrink

# CPCB (India) PM2.5 bands, µg/m³. Used as a guide for a practice session.
BANDS = [
    (30, "Good", "Normal session"),
    (60, "Satisfactory", "Normal session"),
    (90, "Moderate", "Fine for most; asthmatic players keep inhalers handy"),
    (120, "Poor", "Shorten the session, skip long fitness runs"),
    (250, "Very Poor", "Light nets only, or move indoors"),
    (float("inf"), "Severe", "Cancel outdoor practice"),
]


def band(pm25: float) -> dict:
    for upper, name, advice in BANDS:
        if pm25 <= upper:
            return {"name": name, "advice": advice}
    return {"name": "Severe", "advice": BANDS[-1][2]}


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def parse_ts(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def local_hour(dt: datetime, tz_offset_min: int) -> int:
    return (dt + timedelta(minutes=tz_offset_min)).hour


def station_estimate(station, ground, now, target, tz_offset_min):
    """One station's view of one ground at one target time, or None."""
    if station.get("latest_value") is None or not station.get("latest_time"):
        return None
    d_km = haversine_km(ground["lat"], ground["lon"], station["lat"], station["lon"])
    if d_km > MAX_RADIUS_KM:
        return None
    observed = parse_ts(station["latest_time"])
    age_h = max(0.0, (now - observed).total_seconds() / 3600)
    if age_h > MAX_AGE_H:
        return None
    lead_h = max(0.0, (target - now).total_seconds() / 3600)

    profile = station.get("profile") or DEFAULT_PROFILE
    h_obs = local_hour(observed, tz_offset_min)
    h_tgt = local_hour(target, tz_offset_min)
    shifted = float(station["latest_value"]) * profile[h_tgt] / profile[h_obs]

    rel = (REL_ERR_BASE + REL_ERR_PER_KM * d_km
           + REL_ERR_PER_AGE_H * age_h
           + min(REL_ERR_PER_LEAD_H * lead_h, REL_ERR_LEAD_CAP))
    sigma = max(shifted * rel, MIN_SIGMA)
    return {"station_id": station["id"], "value": shifted, "sigma": sigma,
            "distance_km": d_km, "age_h": age_h}


def combine(estimates):
    """Inverse-variance merge. Returns (value, sigma, weight shares)."""
    if not estimates:
        return None, None, {}
    inv = [1 / e["sigma"] ** 2 for e in estimates]
    total = sum(inv)
    value = sum(e["value"] * w for e, w in zip(estimates, inv)) / total
    sigma = math.sqrt(1 / total)
    # Nearby stations share regional error, so the merge can't be much
    # more certain than the single best station.
    sigma = max(sigma, SHARED_ERROR_FLOOR * min(e["sigma"] for e in estimates))
    shares = {e["station_id"]: w / total for e, w in zip(estimates, inv)}
    return value, sigma, shares


def confidence(value, sigma) -> str:
    rel = sigma / max(value, 1e-6)
    if rel < 0.2:
        return "high"
    if rel < 0.4:
        return "medium"
    return "low"


def freshness(age_h: float) -> str:
    if age_h <= 1.5:
        return "fresh"
    if age_h <= 4:
        return "ageing"
    return "stale"


def next_slots(now, tz_offset_min, start_hours, duration_h, horizon_h=24):
    """Upcoming practice slots (UTC datetimes) starting at the given local hours."""
    local_now = now + timedelta(minutes=tz_offset_min)
    base = local_now.replace(minute=0, second=0, microsecond=0)
    slots = []
    for day in (0, 1):
        for h in start_hours:
            start_local = base.replace(hour=h) + timedelta(days=day)
            if start_local < local_now:
                continue  # already started
            if (start_local - local_now).total_seconds() / 3600 > horizon_h:
                continue
            slots.append(start_local - timedelta(minutes=tz_offset_min))
    return sorted(slots)


def evaluate(grounds, stations, now=None, tz_offset_min=330,
             start_hours=(6, 7, 8, 15, 16, 17), duration_h=2):
    now = now or datetime.now(timezone.utc)
    slots = next_slots(now, tz_offset_min, start_hours, duration_h)
    out_grounds, options = [], []

    for g in grounds:
        # Evidence: which stations speak for this ground right now
        now_ests = [e for s in stations
                    if (e := station_estimate(s, g, now, now, tz_offset_min))]
        val, sig, shares = combine(now_ests)
        evidence = []
        for e in sorted(now_ests, key=lambda x: -shares[x["station_id"]]):
            s = next(x for x in stations if x["id"] == e["station_id"])
            evidence.append({
                "station_id": s["id"], "station_name": s["name"],
                "distance_km": round(e["distance_km"], 1),
                "last_reported": s["latest_time"],
                "age_h": round(e["age_h"], 2),
                "freshness": freshness(e["age_h"]),
                "reported_value": round(float(s["latest_value"]), 1),
                "weight_share": round(shares[e["station_id"]], 3),
                "learned_profile": bool(s.get("profile")),
            })

        slot_rows = []
        for start in slots:
            hours = [start + timedelta(hours=i) for i in range(duration_h)]
            per_hour = []
            for t in hours:
                ests = [e for s in stations
                        if (e := station_estimate(s, g, now, t, tz_offset_min))]
                v, sg, _ = combine(ests)
                if v is not None:
                    per_hour.append((v, sg))
            if not per_hour:
                slot_rows.append({"start": start.isoformat(), "available": False})
                continue
            v = sum(p[0] for p in per_hour) / len(per_hour)
            sg = max(p[1] for p in per_hour)
            row = {
                "start": start.isoformat(),
                "start_local": (start + timedelta(minutes=tz_offset_min)).strftime("%a %H:%M"),
                "available": True,
                "pm25": round(v, 1), "sigma": round(sg, 1),
                "plausible_worst": round(v + sg, 1),
                "confidence": confidence(v, sg),
                "band": band(v)["name"],
            }
            slot_rows.append(row)
            options.append({"ground_id": g["id"], "ground_name": g["name"], **row})

        out_grounds.append({
            "id": g["id"], "name": g["name"], "lat": g["lat"], "lon": g["lon"],
            "now": None if val is None else {
                "pm25": round(val, 1), "sigma": round(sig, 1),
                "confidence": confidence(val, sig), "band": band(val),
            },
            "evidence": evidence,
            "slots": slot_rows,
        })

    options.sort(key=lambda o: (o["plausible_worst"], o["start"]))
    best = options[0] if options else None
    pick = None
    if best:
        # If the lowest central estimate belongs to a low-confidence option,
        # say so: it's a gamble rather than a sure thing.
        by_central = min(options, key=lambda o: o["pm25"])
        note = None
        if by_central is not best:
            note = (f"{by_central['ground_name']} at {by_central['start_local']} might be "
                    f"cleaner (~{by_central['pm25']:.0f}), but its reading is "
                    f"{by_central['confidence']}-confidence; the pick is the safer bet.")
        pick = {**best, "advice": band(best["pm25"])["advice"], "note": note}

    return {
        "generated_at": now.isoformat(),
        "tz_offset_min": tz_offset_min,
        "duration_h": duration_h,
        "recommendation": pick,
        "ranked_options": options[:8],
        "grounds": out_grounds,
        "stations": [{
            "id": s["id"], "name": s["name"], "lat": s["lat"], "lon": s["lon"],
            "latest_value": s.get("latest_value"), "latest_time": s.get("latest_time"),
            "age_h": None if not s.get("latest_time") else
                round((now - parse_ts(s["latest_time"])).total_seconds() / 3600, 2),
        } for s in stations],
    }
