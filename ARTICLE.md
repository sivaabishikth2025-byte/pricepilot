# Weekend Annoying Task Challenge: PricePilot

**Tag:** `#productivity`

---

I didn’t set out to “build an AI shopping tool.” I set out to stop lying to myself about prices.

It started on a Tuesday night. I’d been watching the same Jetson board for weeks — NVIDIA’s page one day, an Amazon listing the next, a “deal” email the morning after. Each time the number looked *plausible*. Each time I told myself I’d check again tomorrow with a clearer head. By Friday I’d refreshed the same three tabs enough times that the product page layout was burned into muscle memory, and I still couldn’t answer the only question that mattered: **is this actually a good price right now, or am I just tired of waiting?**

That is the annoying task. Not budgeting. Not researching. The quiet, repetitive ritual of *re-checking* — opening pages, squinting at a number with no context, closing the tab, forgetting what you saw, repeating it next week. It doesn’t feel productive enough to put on a to-do list, which is exactly why it keeps winning.

I wanted something that would take that ritual off my plate: remember the URL, remember what I said I cared about (“under $300,” “don’t bother me unless it’s real”), keep a history so today’s price isn’t floating in a vacuum, and interrupt me only when the answer flips from wait to buy. Not another wishlist. A watchdog with judgment.

That’s how PricePilot started.

## Vision & What the App Does

**Purpose:** PricePilot is a personal price-drop watchdog. You point it at a product, tell it your intent in plain English, and it watches for you — across stores if you want — then tells you **Buy Now** or **Wait**, with a reason and a confidence level. When a watch newly becomes a real buy, it can email you so you don’t have to live inside the dashboard.

**Problem it solves:** The gap between *seeing a price* and *knowing whether to act*. Static “alert me below $X” tools are better than nothing, but they still train you to chase numbers. PricePilot is built for the messier truth: the same dollar amount can be a steal or a trap depending on history, how you usually shop, and whether another retailer is cheaper today.

**What you do with it:**

1. Sign in, paste a product URL, and type something like *“alert me under $250”* or *“tell me when it’s a good deal.”*
2. PricePilot creates the watch immediately, then reads the page in the background (so slow or protected sites don’t time out in your browser).
3. You get a card with the title, current price, a price-history sparkline, and a Buy/Wait verdict.
4. Click **Add store to compare**, paste the same product on another retailer, and it marks the best price.
5. Mark **I bought it** or **Skip** — that feedback becomes private memory, so later verdicts sound less generic and more like *your* shopping style.

One job: stop the weekly re-check loop and replace it with a decision you can trust.

## How I Built It

I treated the weekend like a product constraint, not a hackathon buffet. If a feature didn’t serve “watch → judge → notify,” it didn’t ship.

### Development process

I sketched the loop first: **intent → extract → history → verdict → alert**, then mapped each step to an AWS service. Backend went into a single SAM template early so deploy friction wouldn’t decide architecture for me. Frontend came last as a Market Watch dashboard once the API could create a watch, refresh it, and return a verdict end-to-end.

### Key decisions

**Nova for structure, not chatter.** The interesting use of Bedrock here isn’t a chat box. It’s turning a messy product page and a messy sentence into JSON I can store and reason over — target price, product title, current price, then a Buy/Wait call with confidence.

**Skip per-retailer scrapers.** Writing selectors for every store is a weekend killer. Fetch the page (via a scraping provider when the site is hostile), pull price hints from markup when they exist, and let Nova reconcile what the shopper would actually pay.

**Async reads.** API Gateway will cut you off around thirty seconds. Real pages don’t care. So “Watch it” persists a pending watch and a checker Lambda does the heavy lift with a longer timeout. EventBridge runs that same checker on a schedule so the product stays automatic when I’m not clicking anything.

**Memory as a short profile, not a novel.** Each user gets a compact natural-language summary in DynamoDB. Verdict prompts include it; buy/skip updates rewrite it. Small surface area, noticeable personalization.

**Compare is a first-class action.** Cross-store shopping is part of the original annoyance. A watch holds multiple source URLs; best price wins the card header.

### Challenges and how I overcame them

**Browser said “Failed to fetch” while Lambda looked healthy.** The CORS preflight `OPTIONS` call was hitting the Cognito authorizer because I’d routed `ANY /{proxy+}`. Fix: expose GET/POST/DELETE only and let API Gateway answer OPTIONS without auth. Suddenly the “backend works / UI broken” mystery disappeared.

**Protected and JS-heavy pages.** NVIDIA’s marketplace and similar sites don’t behave like a static HTML receipt. I escalated fetches (render → premium when needed), kept `robots.txt` checks, and moved long work off the request path so the UI never sits on a 30-second knife edge.

**False confidence is worse than no price.** Early on it was too easy to show a number that *looked* extracted. I tightened the pipeline around markup hints + Nova, surface **NO PRICE / unavailable** when we can’t verify a public price, and made the sparkline honest (even one check draws a plot; the slope appears as history grows).

**Auth UX vs Hosted UI.** The product needed a real account boundary for private memory. Cognito stayed; the Market Watch login form talks to Cognito directly so the experience matches the app instead of bouncing people through a generic hosted page.

## AWS Services Used / Architecture Overview

PricePilot is a small serverless loop: **authenticate → accept intent → read the product page → judge the deal → remember the user → notify when it matters.** Amazon Nova is the judgment layer; the rest of AWS is the plumbing that makes it run without me babysitting tabs.

### AWS services used

| Service | Why it’s in the stack |
| --- | --- |
| **Amazon Bedrock (Amazon Nova Lite)** | The “brain”: parses plain-English targets (*“alert me under $250”*), extracts title/price from fetched pages, returns Buy Now / Wait + confidence + reason, and rewrites each user’s short memory profile |
| **AWS Lambda (`api`)** | Dashboard backend — create watches, add compare URLs, decisions, memory reads; queues long work so the browser never waits on a 40–90s scrape |
| **AWS Lambda (`checker`)** | The agent worker — re-fetches every source, updates history, asks Nova for a fresh verdict, emails via SES when a watch newly becomes a Buy |
| **Amazon EventBridge Scheduler** | Hands-off trigger — fires `checker` on a schedule (daily by default) so watches keep updating when nobody is online |
| **Amazon DynamoDB** | Per-user watches, multi-store sources, price history, and memory profiles |
| **Amazon Cognito** | Sign-up / sign-in; JWT authorizer on the API so one user’s memory and watches stay private |
| **Amazon API Gateway (HTTP API)** | Authenticated REST surface the Market Watch UI calls |
| **Amazon SES** | Transactional deal-alert email when the verdict flips to Buy |
| **Amazon S3 + CloudFront** | Static app asset hosting path (alongside the public Netlify URL) |
| **AWS SAM** | Single template that deploys roles, tables, functions, API, Cognito, and the schedule together |

### Architecture overview

```mermaid
flowchart LR
  U[Browser<br/>Market Watch UI]
  COG[Amazon Cognito<br/>JWT]
  APIGW[API Gateway<br/>HTTP API]
  API[Lambda: api]
  CHK[Lambda: checker]
  EB[EventBridge Scheduler<br/>daily]
  BR[Bedrock · Nova Lite]
  DDB[(DynamoDB<br/>watches + memory)]
  SES[Amazon SES]

  U -->|sign in| COG
  U -->|Bearer token| APIGW --> API
  API --> BR
  API --> DDB
  API -.->|async invoke| CHK
  EB -->|schedule| CHK
  CHK --> BR
  CHK --> DDB
  CHK -->|Buy alert| SES --> U
```

**Interactive path:** Browser authenticates with Cognito → calls API Gateway → `api` Lambda talks to Nova + DynamoDB. Creating a watch, adding a store to compare, or hitting **Check now** also **asynchronously invokes** `checker` so page fetches that take longer than API Gateway’s limit still finish.

**Automatic path:** EventBridge Scheduler invokes the **same** `checker` Lambda on a cadence. No user click required — history grows, verdicts refresh, and SES fires only when a watch *newly* becomes worth buying.

### How the agent is triggered

In this app the “agent” is the `checker` Lambda (plus Nova inside it). It is triggered in exactly two ways:

1. **On demand (user-driven)** — `api` calls `lambda:Invoke` with `InvocationType=Event` after watch create / add-source / check-now.
2. **On a schedule (system-driven)** — EventBridge Scheduler rule created by SAM (`rate(1 day)` by default) targets `checker` directly.

That dual trigger is intentional: demos stay snappy with **Check now**, and the annoying weekly task stays solved when you forget the app exists.

*(Architecture diagram image for Builder Center upload: `docs/pricepilot-architecture.png` in the repo.)*

## What You Learned

The useful lesson wasn’t “LLMs can read HTML.” It was **where** to put the model so the rest of the system stays boring and reliable: structured extraction, structured judgment, short memory — then ordinary AWS machinery for schedule, storage, auth, and email.

I also learned that shipping a weekend app is mostly debugging the seams: CORS, timeouts, anti-bot pages, SES sandbox limits, and the gap between a CLI invoke that returns 200 and a browser session that still can’t call the API. Those seams are the difference between a demo and something you can actually hand to someone.

PricePilot didn’t need ten features. It needed one annoying weekly ritual — re-checking prices without context — to finally have an owner that isn’t me.

## Link to App or Repo

- **Live app:** https://priceplot.netlify.app  
- **Public GitHub repo:** https://github.com/sivaabishikth2025-byte/pricepilot  

Sign up on the live app, paste a product URL, set a target in plain English, optionally add a second store to compare, and use **Check now** to watch the history and verdict update.
