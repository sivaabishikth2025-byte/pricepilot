"""Per-user memory: PricePilot remembers each user's habits and decisions.

The memory record holds a short natural-language ``summary`` (fed to Nova as
context on every verdict) plus a structured ``decisions`` log. When a user acts
on a deal (bought / skipped), we record it and let Nova fold it into the summary
so future advice gets more personal over time.
"""
from . import bedrock, db

MAX_DECISIONS = 50


def load_summary(user_id: str) -> str:
    return db.get_memory(user_id).get("summary", "")


def record_decision(user_id: str, watch_title: str, action: str, price, note: str = "") -> dict:
    """action is typically 'bought' or 'skipped'."""
    mem = db.get_memory(user_id)
    event = f"{action} '{watch_title}' at {price}. {note}".strip()
    mem.setdefault("decisions", []).append({
        "ts": db.now_ms(),
        "title": watch_title,
        "action": action,
        "price": price,
        "note": note,
    })
    mem["decisions"] = mem["decisions"][-MAX_DECISIONS:]
    mem["summary"] = bedrock.update_memory(mem.get("summary", ""), event)
    db.put_memory(mem)
    return mem


def remember_observation(user_id: str, observation: str) -> dict:
    """Fold a lightweight observation (e.g. a new watch) into memory."""
    mem = db.get_memory(user_id)
    mem["summary"] = bedrock.update_memory(mem.get("summary", ""), observation)
    db.put_memory(mem)
    return mem
