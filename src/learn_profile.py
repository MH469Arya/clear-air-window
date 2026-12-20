"""Learn-profile Lambda — run by a daily EventBridge schedule (02:30 IST).

Learns each station's own diurnal PM2.5 shape (median per local hour over the
last 14 days, normalised to mean 1). Hours with too little data are blended
with the default winter profile, so a new station degrades gracefully.
"""
import os
import statistics
from datetime import datetime, timedelta, timezone

import store
from scoring import DEFAULT_PROFILE, local_hour, parse_ts

DAYS = 14
MIN_SAMPLES_PER_HOUR = 5


def build_profile(rows, tz_offset_min):
    by_hour = {h: [] for h in range(24)}
    for r in rows:
        by_hour[local_hour(parse_ts(r["SK"]), tz_offset_min)].append(float(r["value"]))
    medians = {h: statistics.median(v) for h, v in by_hour.items() if v}
    if len(medians) < 12:
        return None, 0
    scale = statistics.mean(medians.values()) / statistics.mean(
        DEFAULT_PROFILE[h] for h in medians)
    profile = []
    for h in range(24):
        prior = DEFAULT_PROFILE[h] * scale
        n = len(by_hour[h])
        w = min(1.0, n / MIN_SAMPLES_PER_HOUR)  # trust data as it accumulates
        profile.append(w * medians.get(h, prior) + (1 - w) * prior)
    mean = statistics.mean(profile)
    days = len({parse_ts(r["SK"]).date() for r in rows})
    return [p / mean for p in profile], days


def handler(event, context):
    tz = int(os.environ.get("TZ_OFFSET_MIN", "330"))
    since = (datetime.now(timezone.utc) - timedelta(days=DAYS)).isoformat().replace("+00:00", "Z")
    updated = 0
    for s in store.stations():
        profile, days = build_profile(store.history(s["id"], since), tz)
        if profile:
            store.save_profile(s["id"], profile, days)
            updated += 1
    return {"profiles_updated": updated}
