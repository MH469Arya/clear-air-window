"""Add or update practice grounds.  Usage:
  python scripts/seed_grounds.py <TableName> main "Main Ground" 19.2352 72.9818
"""
import sys
from decimal import Decimal
import boto3

table, gid, name, lat, lon = sys.argv[1:6]
boto3.resource("dynamodb").Table(table).put_item(Item={
    "PK": "GROUND", "SK": gid, "name": name,
    "lat": Decimal(lat), "lon": Decimal(lon)})
print(f"saved {gid}: {name} ({lat}, {lon})")
