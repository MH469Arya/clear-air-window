import sys, pathlib
sys.path[:0] = [str(pathlib.Path(__file__).parents[1] / "src"), str(pathlib.Path(__file__).parent)]
from datetime import timedelta
from scoring import evaluate, station_estimate, combine, haversine_km
from sample_data import scenario

def test_haversine():
    assert abs(haversine_km(19.0, 73.0, 19.1, 73.0) - 11.12) < 0.05

def test_stale_far_reading_is_less_certain():
    now, grounds, stations = scenario()
    main, east = grounds
    near = station_estimate(stations[0], main, now, now, 330)
    far = station_estimate(stations[1], east, now, now, 330)
    assert near["sigma"] / near["value"] < far["sigma"] / far["value"]

def test_time_shift_lowers_dawn_reading_for_afternoon():
    now, grounds, stations = scenario()
    afternoon = now + timedelta(hours=5)  # ~15:00 IST
    e = station_estimate(stations[1], grounds[1], now, afternoon, 330)
    assert e["value"] < stations[1]["latest_value"]

def test_combine_favours_fresh_close_station():
    now, grounds, stations = scenario()
    ests = [station_estimate(s, grounds[0], now, now, 330) for s in stations]
    _, _, shares = combine([e for e in ests if e])
    assert shares["mock-campus"] > 0.8

def test_ignores_readings_older_than_12h():
    now, grounds, stations = scenario()
    stations[1]["latest_time"] = (now - timedelta(hours=13)).isoformat()
    assert station_estimate(stations[1], grounds[1], now, now, 330) is None

def test_evaluate_shape_and_ranking():
    now, grounds, stations = scenario()
    r = evaluate(grounds, stations, now=now)
    worst = [o["plausible_worst"] for o in r["ranked_options"]]
    assert worst == sorted(worst)
    assert r["recommendation"]["plausible_worst"] == worst[0]
    assert all(g["evidence"] for g in r["grounds"])

def test_no_stations_in_range():
    now, grounds, _ = scenario()
    r = evaluate(grounds, [], now=now)
    assert r["recommendation"] is None and r["grounds"][0]["now"] is None
