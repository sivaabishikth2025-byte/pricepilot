"""Amazon Bedrock (Amazon Nova) helpers for PricePilot.

All model reasoning lives here:
  * parse_intent    - turn "alert me under $250" into a structured target
  * extract_product - read a fetched product page and pull name/price/currency
  * deal_verdict    - decide Buy Now / Wait using price history + per-user memory
  * update_memory   - condense a user's learned buying preferences

We use the Bedrock Converse API so the same code works across Nova models.
"""
import json
import os
import re

import boto3

MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "amazon.nova-lite-v1:0")

_client = None


def _bedrock():
    global _client
    if _client is None:
        _client = boto3.client("bedrock-runtime")
    return _client


def _converse(system: str, user: str, max_tokens: int = 800) -> str:
    """Single-turn text call to Nova via the Converse API."""
    resp = _bedrock().converse(
        modelId=MODEL_ID,
        system=[{"text": system}],
        messages=[{"role": "user", "content": [{"text": user}]}],
        inferenceConfig={"maxTokens": max_tokens, "temperature": 0.0, "topP": 0.9},
    )
    return resp["output"]["message"]["content"][0]["text"]


def _json_from(text: str) -> dict:
    """Extract the first JSON object from a model response."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError(f"No JSON object found in model output: {text[:300]}")
    return json.loads(match.group(0))


def _to_float(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    cleaned = re.sub(r"[^0-9.]", "", str(value))
    return float(cleaned) if cleaned else None


# --------------------------------------------------------------------------- #
# 1) Natural-language setup: "alert me under $250" -> structured target
# --------------------------------------------------------------------------- #
def parse_intent(user_text: str, product_title: str = "", product_price=None) -> dict:
    system = (
        "You convert a shopper's plain-English request into a structured price watch. "
        "Return ONLY JSON with keys: target_price (number or null), "
        'intent ("below_target" if they named a price, otherwise "good_deal"), '
        "and note (a short restatement of what they want). "
        "If no explicit price is given, target_price is null and intent is good_deal."
    )
    user = (
        f"Shopper request: {user_text!r}\n"
        f"Product: {product_title!r}\n"
        f"Current price: {product_price}\n"
        "Return the JSON."
    )
    try:
        data = _json_from(_converse(system, user, max_tokens=300))
    except Exception:
        return {"target_price": None, "intent": "good_deal", "note": user_text.strip()}
    return {
        "target_price": _to_float(data.get("target_price")),
        "intent": data.get("intent") or "good_deal",
        "note": data.get("note") or user_text.strip(),
    }


# --------------------------------------------------------------------------- #
# 2) Any-store extraction: read fetched page text, pull product facts
# --------------------------------------------------------------------------- #
def extract_product(page_text: str, title_hint: str = "", price_candidates: list = None) -> dict:
    system = (
        "You are given the visible text of a retail product web page, plus hints "
        "(a likely title and candidate price values pulled from the page's markup). "
        "Extract the product details. Return ONLY JSON with keys: "
        "title (string), price (number, the current selling price the shopper would pay now), "
        "currency (ISO code like USD), in_stock (true/false). "
        "If a value is unknown, use null. Prefer the main product's current price, not "
        "list/original/strikethrough prices, subscription add-ons, or accessory prices. "
        "Use the candidate prices to disambiguate, but only if they match the main product."
    )
    hints = ""
    if title_hint:
        hints += f"TITLE HINT: {title_hint}\n"
    if price_candidates:
        hints += f"PRICE CANDIDATES (from markup): {price_candidates}\n"
    user = f"{hints}\nPAGE TEXT (truncated):\n{page_text[:20000]}\n\nReturn the JSON."
    data = _json_from(_converse(system, user, max_tokens=400))
    return {
        "title": (data.get("title") or "").strip() or None,
        "price": _to_float(data.get("price")),
        "currency": (data.get("currency") or "USD").upper(),
        "in_stock": data.get("in_stock"),
    }


# --------------------------------------------------------------------------- #
# 3) The brain: Buy Now / Wait using history + personal memory
# --------------------------------------------------------------------------- #
def deal_verdict(
    title: str,
    currency: str,
    best_price,
    target_price,
    intent: str,
    history: list,
    memory_summary: str = "",
) -> dict:
    system = (
        "You are a savvy shopping advisor. Decide whether the user should buy now or wait, "
        "using the price history and what you remember about this specific user. "
        'Return ONLY JSON with keys: decision ("buy" or "wait"), '
        'confidence ("low", "medium", or "high"), and reason (one short sentence, '
        "reference concrete numbers like the lowest price seen). Be honest: only say buy "
        "when it is genuinely a good moment given history and the user's preferences."
    )
    prices = [h.get("price") for h in history if h.get("price") is not None]
    low = min(prices) if prices else best_price
    high = max(prices) if prices else best_price
    user = (
        f"Product: {title}\n"
        f"Currency: {currency}\n"
        f"Current best price: {best_price}\n"
        f"Target price: {target_price}\n"
        f"Intent: {intent}\n"
        f"Price history (oldest to newest): {prices}\n"
        f"Lowest ever seen: {low}; Highest ever seen: {high}\n"
        f"What we remember about this user: {memory_summary or 'nothing yet'}\n"
        "Return the JSON verdict."
    )
    try:
        data = _json_from(_converse(system, user, max_tokens=300))
    except Exception:
        hit = target_price is not None and best_price is not None and best_price <= target_price
        return {
            "decision": "buy" if hit else "wait",
            "confidence": "low",
            "reason": "Target reached." if hit else "Not below your target yet.",
        }
    decision = "buy" if str(data.get("decision", "")).lower().startswith("b") else "wait"
    conf = str(data.get("confidence", "medium")).lower()
    if conf not in ("low", "medium", "high"):
        conf = "medium"
    return {
        "decision": decision,
        "confidence": conf,
        "reason": (data.get("reason") or "").strip() or "Based on recent price history.",
    }


# --------------------------------------------------------------------------- #
# 4) Memory: condense what we learned about a user after a decision/outcome
# --------------------------------------------------------------------------- #
def update_memory(previous_summary: str, event_text: str) -> str:
    system = (
        "You maintain a short memory profile of a shopper's buying preferences "
        "(budget sensitivity, categories they care about, how big a discount they wait for, "
        "trusted retailers). Merge the new event into the existing memory. "
        "Return ONLY a concise plain-text summary (max 100 words), no JSON, no preamble."
    )
    user = (
        f"Existing memory: {previous_summary or 'none'}\n"
        f"New event: {event_text}\n"
        "Return the updated memory summary."
    )
    try:
        return _converse(system, user, max_tokens=250).strip()
    except Exception:
        return previous_summary or ""
