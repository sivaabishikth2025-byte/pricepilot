"""DynamoDB access layer for PricePilot.

Two tables:
  * WATCHES_TABLE : per-user watched products (PK=userId, SK=watchId), including
                    sources across stores, price history and the latest verdict.
  * MEMORY_TABLE  : per-user memory profile (PK=userId) - preferences + decision log.
"""
import os
import time
import uuid
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

_ddb = None


def _resource():
    global _ddb
    if _ddb is None:
        _ddb = boto3.resource("dynamodb")
    return _ddb


def _watches():
    return _resource().Table(os.environ["WATCHES_TABLE"])


def _memory():
    return _resource().Table(os.environ["MEMORY_TABLE"])


def now_ms() -> int:
    return int(time.time() * 1000)


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def to_decimal(obj):
    """Recursively convert floats to Decimal for DynamoDB."""
    if isinstance(obj, float):
        return Decimal(str(obj))
    if isinstance(obj, list):
        return [to_decimal(x) for x in obj]
    if isinstance(obj, dict):
        return {k: to_decimal(v) for k, v in obj.items()}
    return obj


def to_native(obj):
    """Recursively convert Decimal back to int/float for JSON responses."""
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    if isinstance(obj, list):
        return [to_native(x) for x in obj]
    if isinstance(obj, dict):
        return {k: to_native(v) for k, v in obj.items()}
    return obj


# ------------------------------- watches ---------------------------------- #
def put_watch(item: dict):
    _watches().put_item(Item=to_decimal(item))
    return item


def get_watch(user_id: str, watch_id: str):
    resp = _watches().get_item(Key={"userId": user_id, "watchId": watch_id})
    return to_native(resp.get("Item"))


def list_watches(user_id: str):
    resp = _watches().query(KeyConditionExpression=Key("userId").eq(user_id))
    return to_native(resp.get("Items", []))


def delete_watch(user_id: str, watch_id: str):
    _watches().delete_item(Key={"userId": user_id, "watchId": watch_id})


def scan_all_watches():
    """Used by the scheduled checker to sweep every user's watches."""
    items, kwargs = [], {}
    while True:
        resp = _watches().scan(**kwargs)
        items.extend(resp.get("Items", []))
        if "LastEvaluatedKey" not in resp:
            break
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
    return to_native(items)


# ------------------------------- memory ------------------------------------ #
def get_memory(user_id: str) -> dict:
    resp = _memory().get_item(Key={"userId": user_id})
    item = resp.get("Item")
    if not item:
        return {"userId": user_id, "summary": "", "preferences": {}, "decisions": []}
    return to_native(item)


def put_memory(item: dict):
    _memory().put_item(Item=to_decimal(item))
    return item
