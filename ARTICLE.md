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

PricePilot replaces the weekly re-check loop with a closed decision system: **observe price → situate it in history → compare retailers → judge Buy vs Wait → interrupt only when that judgment flips.**

You don’t babysit thresholds in a spreadsheet. You hand it a product URL and an intent in natural language; Nova compiles that into a structured watch. From then on the system owns the chore.

**Observation.** Each watch binds one or more live product URLs. On every run the checker fetches those pages, extracts the price a shopper would actually pay, and appends a point to a durable history series. The sparkline is that series made visible — evidence, not chrome.

**Comparison.** The same SKU rarely lives at one address. Multi-store URLs sit on a single watch: every source is re-read, ranked, and collapsed into `bestPrice` / `bestStore` so the verdict is about the market, not whichever tab you opened last.

**Judgment.** Crossing a dollar line is not the product. Nova receives best price, target/intent, history trajectory, and a compact profile of how you tend to buy — then returns **Buy Now** or **Wait** with confidence and a concrete reason (true floors, shallow discounts, “under target but not historically special,” and so on).

**Selective interruption.** Alerts fire on *state change*: newly Buy, or newly across your target. Scheduled sweeps can update history quietly. Email ends “I’ll check again tomorrow”; it does not narrate every scrape.

**Adaptation.** Recorded outcomes (bought vs skipped) fold back into that private profile so later judgments track your real discount tolerance — without turning the product into an open-ended chat.

In short: an automated deal radar with an explainable Buy/Wait policy, not a wishlist with notifications taped on.

## How You Built It

The build order was inverted from a typical weekend demo: lock the agent loop first, then wrap a UI around something that already produced correct state.

Everything hangs off one pipeline — **parse intent → fetch pages → extract facts → append history → judge → notify on change**. SAM went in early so deploy friction couldn’t quietly veto design. The HTTP surface stayed small (`/watches`, check, sources, decision, memory) until that loop returned real Buy/Wait on live retail HTML. Only then did the Market Watch shell get polish.

### Where the model sits

Nova is not a co-pilot in the UI. It is four narrow Converse calls with low temperature and strict shapes: intent → structured watch fields; cleaned page text + markup price candidates → title/price/stock; history + preference summary → Buy/Wait + confidence + reason; buy/skip events → a ≤100-word profile rewrite. If extraction can’t defend a number, the watch goes `unavailable` — silence beats a confident wrong price.

Per-retailer CSS scrapers were rejected on purpose. Selectors die weekly. The path is fetch (direct, then ScraperAPI render, then premium escalation on hard domains), strip noise, harvest `og:` / price-like candidates, let Nova reconcile the selling price, honor `robots.txt`. Compare is a data-model choice, not a second product: one watch owns `sources[]`, and every run collapses them to `bestPrice` / `bestStore` before judgment.

### The seam that actually mattered

API Gateway’s ~30s ceiling and JS-rendered product pages do not coexist politely. Create/check/sources therefore **persist + async-invoke** the `checker` (`InvocationType=Event`) and leave the dashboard polling `status`. The same `checker` is what EventBridge hits on the daily schedule — one worker, two triggers — so “Check now” and the overnight sweep cannot diverge.

Preference personalization stayed deliberately small: a short DynamoDB summary rewritten after decisions, not a retrieval stack. Enough to bias later verdicts; cheap enough to inspect when a judgment feels wrong.

### What broke in production and what we changed

The first “works in curl, dead in the browser” failure was CORS: `ANY /{proxy+}` hung the JWT authorizer on `OPTIONS`. Explicit GET/POST/DELETE routes fixed preflight; path parsing stopped relying on `{proxy+}` parameters.

Plain fetches died on anti-bot walls; render + premium escalation unblocked real listings, with per-source soft-fail so one dead retailer doesn’t poison the watch. Sparklines that looked empty on a single history point were a trust bug as much as a chart bug — draw the point, then grow slope.

The quietest outage was SES: Cognito email and the verified identity differed only by casing, sandbox treated them as different recipients, and the app claimed it had alerted while nothing arrived. Candidate fallback to the verified mailbox casing plus an explicit `SES alert sent` log line closed that gap.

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
