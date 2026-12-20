"""Sample grounds/stations used by tests and the front-end demo."""
from datetime import datetime, timedelta, timezone

def scenario(now=None):
    now = now or datetime(2026, 12, 17, 4, 23, tzinfo=timezone.utc)  # 09:53 IST
    iso = lambda d: d.isoformat().replace("+00:00", "Z")
    grounds = [
        {"id": "main", "name": "Main Ground", "lat": 19.2352, "lon": 72.9818},
        {"id": "east", "name": "East Turf", "lat": 19.1700, "lon": 73.1250},
    ]
    stations = [
        {"id": "mock-campus", "name": "Campus monitor (sample)", "lat": 19.2360, "lon": 72.9810,
         "latest_value": 125.0, "latest_time": iso(now - timedelta(minutes=8))},
        {"id": "mock-far", "name": "City station (sample)", "lat": 19.1960, "lon": 73.0300,
         "latest_value": 140.0, "latest_time": iso(now - timedelta(hours=4, minutes=10))},
    ]
    return now, grounds, stations
