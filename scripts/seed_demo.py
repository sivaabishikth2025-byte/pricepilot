"""Seed a realistic demo watch so you can screenshot PricePilot working instantly.

It writes one product with ~30 days of price history (including a nice dip) and a
matching memory profile straight into DynamoDB, so the dashboard shows a full
sparkline + Buy/Wait verdict without waiting for the scheduled sweep.

Usage:
  python scripts/seed_demo.py --user <YOUR_COGNITO_SUB> \
      --watches-table <WatchesTable> --memory-table <MemoryTable> --region us-east-1

Find your Cognito "sub": sign in to the dashboard, open the browser console, and run
  JSON.parse(atob(sessionStorage.pricepilot_id_token.split('.')[1])).sub
Or just pass --user demo-user if you're testing the API with the x-user-id header.
"""
import argparse
import time
from decimal import Decimal

import boto3


def build_history(base: float, days: int = 30):
    """A gentle downward trend with a clear recent dip to make the demo pop."""
    now = int(time.time() * 1000)
    day = 86_400_000
    prices = []
    for i in range(days):
        # start high, drift down, then dip hard in the last few days
        drift = base - (i * 1.2)
        if i >= days - 4:
            drift -= 30
        prices.append(round(max(drift, base - 55), 2))
    return [{"ts": now - (days - 1 - i) * day, "price": Decimal(str(p))}
            for i, p in enumerate(prices)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", default="demo-user")
    ap.add_argument("--email", default="demo@example.com")
    ap.add_argument("--watches-table", required=True)
    ap.add_argument("--memory-table", required=True)
    ap.add_argument("--region", default="us-east-1")
    args = ap.parse_args()

    ddb = boto3.resource("dynamodb", region_name=args.region)
    history = build_history(279.0)
    best = float(history[-1]["price"])

    watch = {
        "userId": args.user,
        "watchId": "demo-headphones",
        "userEmail": args.email,
        "title": "Sony WH-1000XM5 Wireless Headphones",
        "currency": "USD",
        "targetPrice": Decimal("250"),
        "intent": "below_target",
        "note": "alert me under $250",
        "image": "https://m.media-amazon.com/images/I/61+btxzpfDL._AC_SL1500_.jpg",
        "sources": [
            {"store": "example-electronics.com", "url": "https://example-electronics.com/xm5",
             "price": Decimal(str(best)), "currency": "USD", "image": None, "lastChecked": history[-1]["ts"]},
            {"store": "example-megamart.com", "url": "https://example-megamart.com/sony-xm5",
             "price": Decimal(str(best + 18)), "currency": "USD", "image": None, "lastChecked": history[-1]["ts"]},
        ],
        "bestPrice": Decimal(str(best)),
        "bestStore": "example-electronics.com",
        "history": history,
        "verdict": {
            "decision": "buy",
            "confidence": "high",
            "reason": f"${best:.2f} is the lowest in 30 days and under your $250 target — buy now.",
        },
        "createdAt": history[0]["ts"],
        "updatedAt": history[-1]["ts"],
    }

    memory = {
        "userId": args.user,
        "summary": ("Budget-conscious shopper who waits for 15%+ discounts on electronics, "
                    "prefers well-reviewed audio gear, and trusts example-electronics.com. "
                    "Recently skipped a laptop that was only 8% off."),
        "preferences": {"minDiscountPct": Decimal("15"), "categories": ["electronics", "audio"]},
        "decisions": [
            {"ts": history[10]["ts"], "title": "Dell XPS 13", "action": "skipped",
             "price": Decimal("1099"), "note": "only 8% off, waited"},
        ],
    }

    boto3.resource("dynamodb", region_name=args.region).Table(args.watches_table).put_item(Item=watch)
    ddb.Table(args.memory_table).put_item(Item=memory)
    print(f"Seeded demo watch + memory for user '{args.user}'.")
    print("Open the dashboard (signed in as that user) to see the sparkline and BUY verdict.")


if __name__ == "__main__":
    main()
