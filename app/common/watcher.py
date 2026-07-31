"""Core watch lifecycle shared by the API and the scheduled checker.

A "watch" tracks one product that may be sold at several stores ("sources").
We keep a price-history of the best price over time and a Nova-generated verdict.
"""
from . import bedrock, db, fetch, memory

MAX_HISTORY = 90


def _price_of(source):
    return source.get("price")


def _recompute_best(watch: dict):
    priced = [s for s in watch.get("sources", []) if _price_of(s) is not None]
    if not priced:
        watch["bestPrice"] = None
        watch["bestStore"] = None
        return
    best = min(priced, key=_price_of)
    watch["bestPrice"] = best["price"]
    watch["bestStore"] = best.get("store") or best.get("url")


def _store_name(url: str) -> str:
    try:
        host = url.split("//", 1)[-1].split("/", 1)[0]
        return host.replace("www.", "")
    except Exception:
        return url


PLACEHOLDER_TITLES = {None, "", "Reading product…", "Tracked product"}


def _scrape_source(url: str) -> dict:
    """Read one store. Tries a normal render first, then escalates to premium
    scraping if the fetch fails or no price could be found (protected/anti-bot sites)."""
    page, product = None, {}
    try:
        page = fetch.fetch_product_page(url)
        product = bedrock.extract_product(
            page["text"], page.get("title_hint", ""), page.get("price_candidates"),
        )
    except fetch.RobotsDisallowed:
        raise
    except Exception:
        page = None

    if not product or product.get("price") is None:
        # Escalate to premium (handles protected domains + heavy JS).
        page = fetch.fetch_product_page(url, premium=True)
        product = bedrock.extract_product(
            page["text"], page.get("title_hint", ""), page.get("price_candidates"),
        )

    return {
        "store": _store_name(url),
        "url": url,
        "price": product.get("price"),
        "currency": product.get("currency") or "USD",
        "image": page.get("image") if page else None,
        "inStock": product.get("in_stock"),
        "title": product.get("title"),
        "lastChecked": db.now_ms(),
    }


def create_pending_watch(user_id: str, user_email: str, urls: list, user_text: str) -> dict:
    """Create the watch instantly (no scraping) so the API stays under API Gateway's
    30s limit. A background checker invocation then reads the price."""
    urls = [u for u in urls if u]
    if not urls:
        raise ValueError("No valid product URLs provided.")

    intent = bedrock.parse_intent(user_text, "", None)
    now = db.now_ms()
    watch = {
        "userId": user_id,
        "watchId": db.new_id(),
        "userEmail": user_email,
        "title": "Reading product…",
        "currency": "USD",
        "targetPrice": intent["target_price"],
        "intent": intent["intent"],
        "note": intent["note"],
        "sources": [
            {"store": _store_name(u), "url": u, "price": None, "currency": "USD",
             "image": None, "lastChecked": None}
            for u in urls
        ],
        "image": None,
        "history": [],
        "bestPrice": None,
        "bestStore": None,
        "status": "checking",
        "verdict": {"decision": "wait", "confidence": "low",
                    "reason": "Reading the page and checking the price…"},
        "createdAt": now,
        "updatedAt": now,
    }
    db.put_watch(watch)
    memory.remember_observation(
        user_id,
        f"Started watching a product (intent: {intent['intent']}, target: {intent['target_price']}).",
    )
    return watch


def refresh_watch(watch: dict) -> tuple[dict, bool]:
    """Re-check every source, update history + verdict. Returns (watch, should_alert)."""
    previous_decision = (watch.get("verdict") or {}).get("decision")
    previous_best = watch.get("bestPrice")

    for src in watch.get("sources", []):
        try:
            fresh = _scrape_source(src["url"])
            src.update({
                "price": fresh["price"],
                "image": fresh.get("image") or src.get("image"),
                "inStock": fresh.get("inStock"),
                "title": fresh.get("title") or src.get("title"),
                "currency": fresh.get("currency") or src.get("currency"),
                "lastChecked": fresh["lastChecked"],
            })
        except Exception as exc:  # keep other sources alive if one store fails
            src["error"] = str(exc)[:200]
            src["lastChecked"] = db.now_ms()

    # Fill in the real product title/currency once we've read a store.
    if watch.get("title") in PLACEHOLDER_TITLES:
        found = next((s.get("title") for s in watch.get("sources", []) if s.get("title")), None)
        if found:
            watch["title"] = found
    found_cur = next((s.get("currency") for s in watch.get("sources", []) if s.get("price") is not None), None)
    if found_cur:
        watch["currency"] = found_cur
    if not watch.get("image"):
        watch["image"] = next((s.get("image") for s in watch.get("sources", []) if s.get("image")), None)

    _recompute_best(watch)
    if watch["bestPrice"] is not None:
        watch.setdefault("history", []).append({"ts": db.now_ms(), "price": watch["bestPrice"]})
        watch["history"] = watch["history"][-MAX_HISTORY:]

    if watch["bestPrice"] is None:
        # Couldn't read a price from any source (gated page, no public price, etc.).
        watch["status"] = "unavailable"
        watch["verdict"] = {
            "decision": "wait", "confidence": "low",
            "reason": "Couldn't read a public price from this page. Try a direct retailer "
                      "product link (e.g. Amazon, Best Buy, Walmart).",
        }
    else:
        watch["status"] = "active"
        watch["verdict"] = bedrock.deal_verdict(
            watch["title"], watch["currency"], watch["bestPrice"],
            watch.get("targetPrice"), watch.get("intent", "good_deal"),
            watch.get("history", []), memory.load_summary(watch["userId"]),
        )
    watch["updatedAt"] = db.now_ms()
    db.put_watch(watch)

    should_alert = watch["bestPrice"] is not None and _is_alert_worthy(
        watch, previous_decision, previous_best
    )
    return watch, should_alert


def _is_alert_worthy(watch, previous_decision, previous_best) -> bool:
    verdict = watch.get("verdict") or {}
    best = watch.get("bestPrice")
    target = watch.get("targetPrice")

    # Alert when Nova newly says buy, or the price newly dips under the target.
    newly_buy = verdict.get("decision") == "buy" and previous_decision != "buy"
    crossed_target = (
        target is not None and best is not None and best <= target
        and (previous_best is None or previous_best > target)
    )
    return bool(newly_buy or crossed_target)
