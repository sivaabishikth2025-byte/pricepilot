# Weekend Challenge: Turn One Annoying Task Into an App: PricePilot

**Suggested tags:** `apps` · `#productivity`  
*(Use whichever tag the live challenge page requires.)*

**Publish window reminder:** July 31, 2026 12:00 AM PT – August 3, 2026 1:00 PM PT

---

## Vision & What the App Does

Every week I wasted time on the same small chore: opening product tabs, guessing whether a “sale” was real, forgetting last month’s price, and either buying too early or missing the drop. It never felt like a big task — which is exactly why it kept eating my week.

**PricePilot** turns that annoyance into one clear job done well: *watch a price and tell me when to actually buy.*

You paste a product link and type what you want in plain English — for example, *“alert me under $250”* or *“tell me when it’s a good deal.”* Amazon Nova parses that into a structured target. PricePilot then checks the page (and other stores you add for comparison), tracks price history, and returns a **Buy Now** or **Wait** verdict with a short reason and a confidence level. When a genuine deal appears, it can email you automatically.

From the user’s perspective the flow is simple:

1. Sign up and open the Market Watch dashboard.
2. Paste a URL and a natural-language target, then hit **Watch it**.
3. The card appears immediately as “checking,” then fills in with title, price, sparkline, and verdict.
4. Optionally click **Add store to compare** and paste the same product on another retailer — PricePilot marks the best price.
5. Tap **I bought it** or **Skip** so the app remembers your habits for next time.

This maps directly to the challenge ideas: it sorts/triages “is this worth buying?”, drafts a clear decision, gathers prices in one place, and automates a recurring weekly chore.

## How You Built It

I started from the challenge rule — **one clear job, done well** — and scoped everything around “watch prices and decide Buy vs Wait.”

**Key decisions**

- **Nova instead of per-site scrapers.** Hand-coding Amazon, Best Buy, NVIDIA Marketplace, etc. would have burned the weekend. Fetching the page and asking Amazon Nova (via Amazon Bedrock) for structured JSON (title, price, currency) turned out more flexible.
- **Natural-language setup.** Users shouldn’t fill a form of dropdowns. Nova turns *“alert me under $300”* into a target price and intent.
- **Async price reads.** API Gateway has a hard ~30s limit. Protected sites (and JS-rendered prices) can take longer, so creating a watch returns instantly and a background Lambda does the scrape + Nova extraction.
- **Smart verdicts, not dumb thresholds.** Hitting a target isn’t always a good buy. Nova sees history *and* a per-user memory summary before saying Buy Now or Wait.
- **Cross-store compare.** One watch can hold multiple retailer URLs; PricePilot picks the best current price.
- **Per-user memory.** Buy/skip decisions update a short memory profile in DynamoDB that future verdicts use as context.

**Challenges and how I solved them**

- **CORS / auth on OPTIONS.** A catch-all `ANY` route made Cognito block browser preflights. Fix: route only GET/POST/DELETE so API Gateway handles OPTIONS without auth.
- **Anti-bot / JS pages.** Plain fetches failed on many retailers. I added ScraperAPI (with render + premium escalation) and still respect each site’s `robots.txt`.
- **Hallucinated or missing prices.** Extraction uses markup price hints plus Nova; if no public price can be verified, the UI shows “NO PRICE” instead of guessing forever behind a timeout.
- **Empty sparklines.** Early cards with one price point drew nothing. The frontend now always renders a sparkline (flat line for a single check; real slope as history grows).

The frontend is a Market Watch style dashboard (filters, ticker, verdict cards). Auth is Amazon Cognito (email/password + verification). Infrastructure is one AWS SAM template.

## AWS Services Used / Architecture Overview

| Service | Role |
| --- | --- |
| **Amazon Bedrock (Amazon Nova Lite)** | Parse NL targets, extract product facts from pages, generate Buy/Wait verdicts, update memory |
| **AWS Lambda** | `api` (dashboard backend) and `checker` (scheduled + on-demand price sweeps) |
| **Amazon EventBridge Scheduler** | Daily automatic re-check of every watch — the “hands-off” trigger |
| **Amazon DynamoDB** | Watches, price history, per-user memory |
| **Amazon SES** | Deal-alert emails when a watch newly becomes a buy |
| **Amazon Cognito** | Sign-up / sign-in; JWT authorizer on the API |
| **Amazon API Gateway (HTTP API)** | Authenticated REST endpoints |
| **Amazon S3 + CloudFront** | Static app hosting / alternate CDN path |
| **AWS SAM** | Infrastructure as code for the whole stack |

**How the agent / checker is triggered**

1. **Interactive:** User adds a watch or clicks Check now → `api` Lambda queues work → asynchronously invokes `checker`.
2. **Automatic:** EventBridge Scheduler fires `checker` on a schedule (default daily) with no user action.

```
Browser (dashboard)
   │ Cognito JWT
   ▼
API Gateway ──► Lambda: api ──► Bedrock Nova + DynamoDB
                     │
                     └──(async)──► Lambda: checker ──► fetch page ──► Nova
EventBridge (daily) ─────────────► Lambda: checker ──► DynamoDB + SES email
```

*(Mermaid diagram also available in the repo at `docs/architecture.md`.)*

## What You Learned

I learned that for this class of problem, **Bedrock/Nova is most valuable as reliable structure extraction and judgment**, not as a chatbot wrapper. Asking for JSON (title, price, verdict) kept the app demoable and testable.

I also learned operational AWS details that don’t show up in tutorials until you ship: CORS + JWT authorizers, API Gateway timeouts vs long scrapes, SES sandbox vs production, and the difference between “it works in `curl`” and “it works in the browser.”

Personalization was surprisingly cheap: a short memory string in DynamoDB, passed into the verdict prompt and refreshed after buy/skip, made recommendations feel less generic without building a full ML pipeline.

Finally, Free Tier + SAM made it realistic to stand up Cognito, DynamoDB, Lambda, EventBridge, SES, and Bedrock in one weekend and still keep the product focused on one annoying task.

## Link to App or Repo

- **Live app:** https://priceplot.netlify.app  
- **Public repository:** https://github.com/sivaabishikth2025-byte/pricepilot  
- **AWS region:** us-east-1 (SAM stack `pricepilot`)

**How to try it:** Create an account → paste a product URL → type something like *“alert me under $400”* → Watch it. Use **Add store to compare** for a second retailer. Use **Check now** to refresh; click **I bought it** / **Skip** to teach memory.

---

### Copy-paste checklist before you publish on Builder Center

- [ ] Title includes the exact challenge phrase required on the submission page  
- [ ] Tag set to whatever the page requires (`apps` and/or `#productivity`)  
- [ ] Article is 500+ words and includes all five sections above  
- [ ] Live link opens without login walls on the marketing shell (sign-in is expected for watches)  
- [ ] Repo is public and README/article match the deployed app  
