"""PricePilot HTTP API (behind API Gateway + Cognito JWT authorizer).

Routes:
  GET    /watches                  list the signed-in user's watches
  POST   /watches                  create a watch from a URL + NL request
  GET    /watches/{watchId}        fetch one watch
  DELETE /watches/{watchId}        remove a watch
  POST   /watches/{watchId}/check  re-check now (great for live demos)
  POST   /watches/{watchId}/decision  record 'bought'/'skipped' -> updates memory
  GET    /memory                   view what PricePilot remembers about the user
"""
import json
import os

import boto3

from common import db, memory, watcher

CHECKER_FUNCTION = os.environ.get("CHECKER_FUNCTION", "")
_lambda = None


def _invoke_checker(user_id: str, watch_id: str):
    """Fire-and-forget the checker so slow/premium fetches don't hit the 30s API limit."""
    global _lambda
    if not CHECKER_FUNCTION:
        return
    if _lambda is None:
        _lambda = boto3.client("lambda")
    _lambda.invoke(
        FunctionName=CHECKER_FUNCTION,
        InvocationType="Event",
        Payload=json.dumps({"userId": user_id, "watchId": watch_id}).encode(),
    )

CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type,Authorization,X-User-Id,X-User-Email",
    "Access-Control-Allow-Methods": "GET,POST,DELETE,OPTIONS",
}


def _resp(status: int, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", **CORS},
        "body": json.dumps(body, default=str),
    }


def _identity(event):
    """Prefer the verified Cognito JWT; fall back to headers for local testing."""
    try:
        claims = event["requestContext"]["authorizer"]["jwt"]["claims"]
        return claims.get("sub"), claims.get("email")
    except (KeyError, TypeError):
        headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
        return headers.get("x-user-id", "demo-user"), headers.get("x-user-email")


def _body(event) -> dict:
    if not event.get("body"):
        return {}
    try:
        return json.loads(event["body"])
    except json.JSONDecodeError:
        return {}


def handler(event, _context):
    method = event["requestContext"]["http"]["method"]
    path = event["requestContext"]["http"]["path"]
    if method == "OPTIONS":
        return _resp(200, {"ok": True})

    user_id, user_email = _identity(event)

    # Parse the route from the path so we don't depend on {proxy+} path parameters.
    segments = [s for s in path.strip("/").split("/") if s]
    watch_id = segments[1] if len(segments) >= 2 and segments[0] == "watches" else None
    sub_action = segments[2] if len(segments) >= 3 else None

    try:
        if segments == ["watches"] and method == "GET":
            return _resp(200, {"watches": db.list_watches(user_id)})

        if segments == ["watches"] and method == "POST":
            body = _body(event)
            text = (body.get("text") or "").strip()
            urls = body.get("urls") or ([body["url"]] if body.get("url") else [])
            if not urls:
                return _resp(400, {"error": "Provide at least one product 'url'."})
            watch = watcher.create_pending_watch(user_id, user_email, urls, text)
            _invoke_checker(user_id, watch["watchId"])  # background price read
            return _resp(201, {"watch": watch})

        if watch_id and sub_action == "check" and method == "POST":
            watch = db.get_watch(user_id, watch_id)
            if not watch:
                return _resp(404, {"error": "Watch not found."})
            watch["status"] = "checking"
            db.put_watch(watch)
            _invoke_checker(user_id, watch_id)  # background re-check
            return _resp(202, {"queued": True, "watchId": watch_id})

        if watch_id and sub_action == "decision" and method == "POST":
            body = _body(event)
            watch = db.get_watch(user_id, watch_id)
            if not watch:
                return _resp(404, {"error": "Watch not found."})
            action = body.get("action", "skipped")
            mem = memory.record_decision(
                user_id, watch["title"], action, watch.get("bestPrice"), body.get("note", "")
            )
            return _resp(200, {"memory": mem})

        if watch_id and sub_action is None and method == "GET":
            watch = db.get_watch(user_id, watch_id)
            return _resp(200, {"watch": watch}) if watch else _resp(404, {"error": "Not found."})

        if watch_id and sub_action is None and method == "DELETE":
            db.delete_watch(user_id, watch_id)
            return _resp(200, {"deleted": watch_id})

        if segments == ["memory"] and method == "GET":
            return _resp(200, {"memory": db.get_memory(user_id)})

        return _resp(404, {"error": f"No route for {method} {path}"})

    except ValueError as exc:
        return _resp(400, {"error": str(exc)})
    except Exception as exc:  # noqa: BLE001 - surface a clean error to the client
        return _resp(500, {"error": f"Internal error: {exc}"})
