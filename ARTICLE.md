# Weekend Annoying Task Challenge: PricePilot

**Tag:** `#productivity`

---

I didn’t set out to “build an AI shopping tool.” I set out to stop lying to myself about prices.

It started on a Tuesday night. I’d been watching the same Jetson board for weeks — NVIDIA’s page one day, an Amazon listing the next, a “deal” email the morning after. Each time the number looked *plausible*. Each time I told myself I’d check again tomorrow with a clearer head. By Friday I’d refreshed the same three tabs enough times that the product page layout was burned into muscle memory, and I still couldn’t answer the only question that mattered: **is this actually a good price right now, or am I just tired of waiting?**

That is the annoying task. Not budgeting. Not researching. The quiet, repetitive ritual of *re-checking* — opening pages, squinting at a number with no context, closing the tab, forgetting what you saw, repeating it next week. It doesn’t feel productive enough to put on a to-do list, which is exactly why it keeps winning.

I wanted something that would take that ritual off my plate: remember the URL, remember what I said I cared about (“under $300,” “don’t bother me unless it’s real”), keep a history so today’s price isn’t floating in a vacuum, and interrupt me only when the answer flips from wait to buy. Not another wishlist. A watchdog with judgment — and enough architecture behind it that the judgment still runs when I’m offline.

That’s how PricePilot started.

## Vision

The vision is not “another price tracker.” Trackers already exist. The gap is **judgment under uncertainty**.

A raw number on a product page is incomplete information. Without history, you don’t know if $379 is a floor or a trap. Without cross-store context, you don’t know if Amazon is beating the manufacturer’s marketplace or the other way around. Without memory of how *you* behave — whether you wait for deeper cuts on electronics, whether you skip soft discounts — a bot that screams every time a threshold is crossed trains you to ignore it.

PricePilot’s vision is a **personal deal radar**: an always-on system that owns the weekly re-check ritual, reasons over history and preference, and interrupts only when acting is smarter than waiting. It should feel less like a spreadsheet and more like a careful shopping partner that happens to be implemented as serverless AWS + Amazon Nova.

The non-negotiables baked into that vision:

- **Automatic** — EventBridge must keep checking when I forget the tab.
- **Explainable** — every Buy/Wait comes with a reason and a confidence level, not a mysterious score.
- **Personal** — private accounts, private memory; your skips teach the next verdict.
- **Honest** — if a public price can’t be verified, say so. False confidence is worse than silence.
- **Comparable** — the real world has more than one URL for the same kit; the product has to respect that.

## What the App Does

PricePilot is a personal price-drop watchdog with an AI judgment layer.

### Core user journey

1. **Sign up / sign in** through Amazon Cognito (email + password, with verification). Each account gets an isolated data plane in DynamoDB.
2. **Add a watch** by pasting a product URL and typing intent in plain English — *“alert me under $250”*, *“tell me when it’s a good deal”*, *“ping me under 300.”* You don’t fill a rigid form of currency dropdowns; Nova interprets the sentence.
3. **Immediate acknowledgment, deferred work.** The UI creates the watch instantly in a `checking` state so the browser isn’t held hostage by a 40–90 second scrape. A background `checker` Lambda does the heavy lifting.
4. **Live card.** Once the page is read, the Market Watch dashboard shows product title, current price, best store, a price-history sparkline, and a **Buy Now** or **Wait** badge with confidence and a one-line reason.
5. **Cross-store compare.** **Add store to compare** attaches another retailer’s URL to the *same* watch. PricePilot re-reads all sources and marks the best price. This is how you put NVIDIA Marketplace and Amazon on one decision surface instead of two tabs.
6. **Teach memory.** **I bought it** or **Skip** writes an outcome into your memory profile. Future verdicts receive that summary as context, so the system can bias toward how you actually shop.
7. **Hands-off alerts.** On a schedule (and on demand), the checker re-evaluates. When a watch *newly* becomes a Buy — or newly crosses your target — Amazon SES emails you a short alert with the verdict and a link back to the dashboard.

### What “done” looks like for the annoying task

Before: open three tabs, guess, close, repeat next week.  
After: the system owns the loop; you only show up when there’s a reasoned Buy, or when you want to steer memory / add another store.

## How You Built It

### Development process

I started from the loop, not the UI:

**intent → fetch page → extract facts → append history → judge → (optional) notify**

Each arrow had to map to something durable on AWS. I put infrastructure in AWS SAM early so “how do we deploy?” wouldn’t quietly veto good design. The API contract stabilized next (`/watches`, `/watches/{id}/check`, `/watches/{id}/sources`, `/watches/{id}/decision`, `/memory`). Only after create → check → verdict worked end-to-end did the Market Watch frontend get serious polish (ticker, filters, sparklines, compare CTA).

### Key decisions

**1. Amazon Nova as structured intelligence, not a chatbot.**  
Bedrock’s job in PricePilot is three narrow prompts with JSON (or short text) outputs:

- **Intent parsing** — turn natural language into `{ target_price, intent, note }`.
- **Product extraction** — from cleaned page text + markup price hints → `{ title, price, currency, in_stock }`.
- **Deal verdict** — given history + memory summary → `{ decision: buy|wait, confidence, reason }`.
- **Memory condensation** — fold a buy/skip event into a ≤100-word profile.

Temperature is pinned low. The Converse API keeps the integration boring and testable.

**2. No hand-written per-retailer scrapers.**  
Selectors for every store would have burned the weekend and aged instantly. Instead: fetch HTML (direct or via ScraperAPI with JS render / premium escalation for protected domains), strip scripts/styles, harvest `og:title` / price-like candidates from markup, then let Nova reconcile the selling price. Respect `robots.txt` before fetch.

**3. Async boundary at API Gateway.**  
Gateway’s ~30s ceiling is real. Protected pages are slower. So `POST /watches` and `POST .../check` / `.../sources` persist state and **asynchronously invoke** the `checker` Lambda (`InvocationType=Event`) with a longer timeout. The UI polls until `status` leaves `checking`.

**4. Dual trigger for the same worker.**  
One `checker` function serves demos (**Check now**) and production automation (EventBridge schedule). Same code path, fewer surprises.

**5. Memory as a compact artifact.**  
Not a vector database. A short natural-language summary in DynamoDB, rewritten by Nova after decisions. Cheap, inspectable, enough to personalize.

**6. Compare as data model, not a separate product.**  
A watch is `{ sources: [{ store, url, price, ... }], bestPrice, bestStore, history[], verdict }`. Adding a store is appending a source and re-running the checker.

### Challenges and how we overcame them

**CORS preflight vs Cognito.**  
Routing `ANY /{proxy+}` forced the JWT authorizer onto `OPTIONS`. Browsers failed with “Failed to fetch” while `curl` looked fine. Fix: explicit GET/POST/DELETE routes so API Gateway answers OPTIONS without auth; parse `watchId` from the path instead of relying on `{proxy+}` path parameters.

**Hostile / JS-rendered retail pages.**  
Plain `urllib` died on anti-bot walls. ScraperAPI with `render=true`, and premium escalation when a normal render returns no price or errors, unblocked real retailers. Still fail soft per-source so one dead store doesn’t kill the watch.

**False prices and empty charts.**  
Early demos could look “smart” while being wrong. Tightened extraction with markup candidates; surface `unavailable` / NO PRICE when nothing trustworthy appears; sparklines draw even with one point so the card never looks broken, then gain slope as history grows.

**SES sandbox + email casing.**  
Cognito stored `sivaabishikth2025@gmail.com` while SES had verified `Sivaabishikth2025@gmail.com`. Sandbox identity checks treated that as unverified → silent non-delivery even when the app thought it “alerted.” Fix: recipient candidate fallback to the verified sender casing when it’s the same mailbox, plus verify both identities; log explicit `SES alert sent` lines.

**Auth UX.**  
Hosted UI works, but the Market Watch design needed an in-app login. Cognito `USER_PASSWORD_AUTH` + SignUp/ConfirmSignUp from the browser kept accounts real without breaking the product shell.

## AWS Services Used

| Service | Responsibility in PricePilot |
| --- | --- |
| **Amazon Bedrock — Amazon Nova Lite** | NL target parsing; multimodal-friendly page understanding via text extraction prompts; Buy/Wait judgment; memory rewrite |
| **AWS Lambda — `api`** | Authenticated CRUD for watches; queue checker; expose memory and decisions |
| **AWS Lambda — `checker`** | Scheduled/on-demand agent: fetch → extract → history → verdict → SES |
| **Amazon EventBridge Scheduler** | Time-based trigger for `checker` (default `rate(1 day)`) |
| **Amazon DynamoDB** | `Watches` table (PK `userId`, SK `watchId`) and `Memory` table (PK `userId`) |
| **Amazon Cognito** | User pool, app client, JWT issuer for API Gateway |
| **Amazon API Gateway (HTTP API)** | JWT authorizer + routes for the dashboard |
| **Amazon SES** | Transactional Buy alerts to the signed-in user’s email |
| **Amazon S3 + Amazon CloudFront** | Static hosting path for app assets |
| **AWS IAM** (via SAM) | Least-privilege roles: DynamoDB CRUD, `bedrock:InvokeModel`, `ses:SendEmail`, `lambda:InvokeFunction` |
| **AWS SAM / CloudFormation** | Reproducible one-stack deploy of the entire backend |

Supporting (non-AWS but in the path): a scraping provider for JS/anti-bot fetch when needed; Netlify for the public HTTPS UI at [priceplot.netlify.app](https://priceplot.netlify.app).

## Architecture Overview

### High-level design

PricePilot separates **request latency** from **page intelligence**:

- The **control plane** (`api` + API Gateway + Cognito) must stay fast and boring.
- The **data/agent plane** (`checker` + Bedrock + fetch + SES) may take longer and is triggered either by the control plane or by EventBridge.

```mermaid
flowchart TB
  subgraph Client
    UI[Market Watch UI]
  end

  subgraph Identity
    COG[Amazon Cognito]
  end

  subgraph Edge
    APIGW[API Gateway HTTP API<br/>JWT authorizer]
  end

  subgraph Compute
    API[Lambda api]
    CHK[Lambda checker]
  end

  subgraph Intelligence
    BR[Amazon Bedrock<br/>Nova Lite]
  end

  subgraph State
    W[(DynamoDB Watches)]
    M[(DynamoDB Memory)]
  end

  subgraph Messaging
    SES[Amazon SES]
  end

  subgraph Schedule
    EB[EventBridge Scheduler]
  end

  UI -->|sign-up / sign-in| COG
  UI -->|Authorization: Bearer id_token| APIGW --> API
  API --> W
  API --> M
  API -->|Converse: intent / memory| BR
  API -.->|async Invoke| CHK
  EB -->|rate schedule| CHK
  CHK -->|fetch product HTML| NET[Retail sites via fetch/ScraperAPI]
  CHK -->|Converse: extract + verdict| BR
  CHK --> W
  CHK --> M
  CHK -->|Buy alert| SES --> UI
```

### Data model (short)

**Watch item:** user identity, title, currency, `targetPrice`, `intent`, `note`, `sources[]` (per-store URL/price/image/errors), `bestPrice` / `bestStore`, `history[]` of `{ ts, price }`, `verdict`, `status` (`checking` | `active` | `unavailable`), timestamps.

**Memory item:** `summary` string + recent `decisions[]` for audit/debug.

### How the agent is triggered

In this system the **agent** is the `checker` Lambda: it gathers evidence (pages + history + memory), calls Nova for a verdict, mutates state, and may act (email).

**Trigger A — user-driven (interactive demos and immediate feedback)**  
Events: create watch, add compare source, Check now / Check all.  
Mechanism: `api` calls `lambda:Invoke` with `InvocationType=Event` and payload `{ userId, watchId }`.  
Why: keeps API Gateway under its timeout while still giving a “check right now” path for screenshots and debugging.

**Trigger B — system-driven (the actual solution to the weekly chore)**  
EventBridge Scheduler rule, defined in SAM, invokes `checker` on a cadence with an empty/sweep payload.  
`checker` scans all watches, refreshes each source, updates history/verdicts, and sends SES only when `_is_alert_worthy` says the situation *newly* became a Buy or newly crossed the user’s target — so you don’t get spammed on every daily run.

### AI architecture details

| Prompt role | Inputs | Output contract |
| --- | --- | --- |
| Intent | User sentence + optional title/price | JSON target + intent enum |
| Extract | Cleaned page text, title hint, price candidates | JSON title/price/currency/stock |
| Verdict | Title, best price, target, intent, history series, memory summary | JSON buy/wait + confidence + reason |
| Memory | Prior summary + event text | Short plain-text profile |

Failure modes are deliberate: extraction miss → `unavailable`; Bedrock blip on verdict → conservative heuristic (target compare) with low confidence; single-source fetch error → keep other sources alive.

### Security & tenancy

- Cognito JWT required on mutating/reading APIs (after the CORS fix, OPTIONS is unauthenticated by design).
- DynamoDB keys are scoped by `userId` from token `sub`.
- Secrets like the scraper key are SAM `NoEcho` parameters → Lambda environment, never shipped in the frontend bundle.
- `robots.txt` consulted before fetch; privacy/terms pages document collection of email, watches, and memory.

*(Static diagram for Builder Center upload: [`docs/pricepilot-architecture.png`](https://github.com/sivaabishikth2025-byte/pricepilot/blob/main/docs/pricepilot-architecture.png).)*

## What You Learned

**Put the model where contracts are tight.** Nova earns its keep as a parser and a judge with JSON boundaries — not as an open-ended chat bolted onto a CRUD app. That kept evaluation (Pass/Fail for “does it work?”) straightforward: you can see the watch, the history, the verdict, and the email path.

**Serverless timeouts are product design.** The async checker wasn’t a nice-to-have; it was the difference between “works on Amazon” and “works on protected enterprise marketplaces.” EventBridge then turned the same worker into the actual chore-killer.

**Seams beat slogans.** CORS + JWT, SES sandbox identity casing, anti-bot HTML, and empty sparklines taught more than any architecture slide. Logging `SES alert sent` with the real subject line mattered as much as the prompt text.

**Personalization can be small.** A hundred-word memory summary, updated on buy/skip, changed the feel of verdicts without a recommendation platform.

**One annoying task is a feature filter.** Every time scope tried to creep (“portfolio analytics,” “coupon scraping,” “social sharing”), the original Tuesday-night Jetson loop pulled it back: watch, judge, notify.

## Link to App or Repo

- **Live app:** https://priceplot.netlify.app  
- **Public GitHub repository:** https://github.com/sivaabishikth2025-byte/pricepilot  

To reproduce the story in the product: sign up → add a product URL with a plain-English target → optionally **Add store to compare** → **Check now** → mark buy/skip to grow memory → wait for schedule or force a check when you want an SES alert on a real Buy.
