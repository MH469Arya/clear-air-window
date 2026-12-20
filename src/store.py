"""DynamoDB single-table layout (table name in env TABLE_NAME).

  PK="GROUND"        SK=<ground_id>   name, lat, lon
  PK="STATION"       SK=<station_id>  name, lat, lon, provider,
                                      latest_value, latest_time, profile[24]
  PK="READ#<sid>"    SK=<iso time>    value, ttl   (raw history, 15-day TTL)

The recommend Lambda only needs two Query calls (GROUND + STATION), so it
stays fast no matter how much history piles up.
"""
import os
import time
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

_table = None
HISTORY_TTL_DAYS = 15


def table():
    global _table
    if _table is None:
        _table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    return _table


def _plain(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, list):
        return [_plain(x) for x in v]
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    return v


def _query_all(pk, **kw):
    items, start = [], None
    while True:
        args = {"KeyConditionExpression": Key("PK").eq(pk), **kw}
        if start:
            args["ExclusiveStartKey"] = start
        resp = table().query(**args)
        items += resp["Items"]
        start = resp.get("LastEvaluatedKey")
        if not start:
            return [_plain(i) for i in items]


def grounds():
    return [{"id": i["SK"], **{k: i[k] for k in ("name", "lat", "lon")}}
            for i in _query_all("GROUND")]


def stations():
    out = []
    for i in _query_all("STATION"):
        i["id"] = i.pop("SK")
        i.pop("PK", None)
        out.append(i)
    return out


def put_ground(gid, name, lat, lon):
    table().put_item(Item={"PK": "GROUND", "SK": gid, "name": name,
                           "lat": Decimal(str(lat)), "lon": Decimal(str(lon))})


def upsert_station_meta(sid, name, lat, lon, provider):
    table().update_item(
        Key={"PK": "STATION", "SK": sid},
        UpdateExpression="SET #n=:n, lat=:la, lon=:lo, provider=:p",
        ExpressionAttributeNames={"#n": "name"},
        ExpressionAttributeValues={":n": name, ":la": Decimal(str(lat)),
                                   ":lo": Decimal(str(lon)), ":p": provider},
    )


def record_reading(sid, iso_time, value):
    """Store history and advance the station's 'latest' only if newer."""
    val = Decimal(str(round(value, 2)))
    try:
        table().put_item(
            Item={"PK": f"READ#{sid}", "SK": iso_time, "value": val,
                  "ttl": int(time.time()) + HISTORY_TTL_DAYS * 86400},
            ConditionExpression="attribute_not_exists(SK)",
        )
    except table().meta.client.exceptions.ConditionalCheckFailedException:
        return False  # already have this reading
    try:
        table().update_item(
            Key={"PK": "STATION", "SK": sid},
            UpdateExpression="SET latest_value=:v, latest_time=:t",
            ConditionExpression="attribute_not_exists(latest_time) OR latest_time < :t",
            ExpressionAttributeValues={":v": val, ":t": iso_time},
        )
    except table().meta.client.exceptions.ConditionalCheckFailedException:
        pass  # an older reading arrived late; history kept, latest unchanged
    return True


def history(sid, since_iso):
    return _query_all(f"READ#{sid}",
                      **{"KeyConditionExpression": Key("PK").eq(f"READ#{sid}")
                         & Key("SK").gte(since_iso)})


def save_profile(sid, profile, coverage_days):
    table().update_item(
        Key={"PK": "STATION", "SK": sid},
        UpdateExpression="SET profile=:p, profile_days=:d",
        ExpressionAttributeValues={":p": [Decimal(str(round(x, 4))) for x in profile],
                                   ":d": coverage_days},
    )
