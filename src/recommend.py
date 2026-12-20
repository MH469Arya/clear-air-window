"""Recommend Lambda — behind a Lambda Function URL, called by the Amplify site.

GET /?hours=6,7,16,17&duration=2
Returns the pick, ranked ground×slot options, and the evidence per ground
(which stations, how far, when each last reported).
"""
import json
import os

import store
from scoring import evaluate


def handler(event, context):
    q = (event or {}).get("queryStringParameters") or {}
    try:
        hours = tuple(sorted({int(h) for h in q.get("hours", "6,7,8,15,16,17").split(",")
                              if 0 <= int(h) <= 23}))
        duration = min(max(int(q.get("duration", "2")), 1), 4)
    except ValueError:
        return {"statusCode": 400, "body": json.dumps({"error": "bad hours/duration"})}

    result = evaluate(store.grounds(), store.stations(),
                      tz_offset_min=int(os.environ.get("TZ_OFFSET_MIN", "330")),
                      start_hours=hours or (6, 7, 8, 15, 16, 17), duration_h=duration)
    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json", "Cache-Control": "max-age=60"},
        "body": json.dumps(result),
    }
