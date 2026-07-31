"""Scheduled price checker for PricePilot.

Triggered by Amazon EventBridge Scheduler. Sweeps every user's watches,
re-checks prices across their stores, asks Nova for a fresh Buy/Wait verdict
(personalized with that user's memory), and emails an alert via Amazon SES
when something becomes genuinely worth buying.

Can also be invoked with {"userId","watchId"} to re-check a single watch.
"""
import os

import boto3

from common import db, watcher

SENDER_EMAIL = os.environ.get("SENDER_EMAIL", "")
DASHBOARD_URL = os.environ.get("DASHBOARD_URL", "")

_ses = None


def _ses_client():
    global _ses
    if _ses is None:
        _ses = boto3.client("ses")
    return _ses


def _send_alert(watch: dict):
    to_addr = watch.get("userEmail")
    if not to_addr or not SENDER_EMAIL:
        return
    verdict = watch.get("verdict") or {}
    cur = watch.get("currency", "USD")
    subject = f"PricePilot: {verdict.get('decision', 'update').upper()} - {watch['title']}"
    lines = [
        f"{watch['title']}",
        f"Best price now: {cur} {watch.get('bestPrice')} at {watch.get('bestStore')}",
        f"Verdict: {verdict.get('decision', '').upper()} "
        f"({verdict.get('confidence', '')} confidence)",
        f"Why: {verdict.get('reason', '')}",
    ]
    if watch.get("targetPrice") is not None:
        lines.append(f"Your target: {cur} {watch['targetPrice']}")
    if DASHBOARD_URL:
        lines.append(f"\nOpen your dashboard: {DASHBOARD_URL}")
    body = "\n".join(lines)
    try:
        _ses_client().send_email(
            Source=SENDER_EMAIL,
            Destination={"ToAddresses": [to_addr]},
            Message={
                "Subject": {"Data": subject},
                "Body": {"Text": {"Data": body}},
            },
        )
    except Exception as exc:  # noqa: BLE001
        print(f"SES send failed for {to_addr}: {exc}")


def handler(event, _context):
    event = event or {}

    if event.get("watchId") and event.get("userId"):
        watches = [db.get_watch(event["userId"], event["watchId"])]
    else:
        watches = db.scan_all_watches()

    checked, alerted = 0, 0
    for watch in watches:
        if not watch:
            continue
        try:
            watch, should_alert = watcher.refresh_watch(watch)
            checked += 1
            if should_alert:
                _send_alert(watch)
                alerted += 1
        except Exception as exc:  # noqa: BLE001 - one bad watch shouldn't stop the sweep
            print(f"Failed to refresh watch {watch.get('watchId')}: {exc}")

    result = {"checked": checked, "alerted": alerted}
    print(f"PricePilot sweep complete: {result}")
    return result
