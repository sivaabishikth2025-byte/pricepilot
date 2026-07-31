# Weekend Annoying Task Challenge: PricePilot

**Tag:** `#productivity`

---

I didn’t set out to “build an AI shopping tool.” I set out to stop lying to myself about prices.

It started on a Tuesday night. I’d been watching the same Jetson board for weeks — NVIDIA’s page one day, an Amazon listing the next, a “deal” email the morning after. Each time the number looked *plausible*. Each time I told myself I’d check again tomorrow with a clearer head. By Friday I’d refreshed the same three tabs enough times that the product page layout was burned into muscle memory, and I still couldn’t answer the only question that mattered: **is this actually a good price right now, or am I just tired of waiting?**

That is the annoying task. Not budgeting. Not researching. The quiet, repetitive ritual of *re-checking* — opening pages, squinting at a number with no context, closing the tab, forgetting what you saw, repeating it next week. It doesn’t feel productive enough to put on a to-do list, which is exactly why it keeps winning.

I wanted something that would take that ritual off my plate: remember the URL, remember what I said I cared about (“under $300,” “don’t bother me unless it’s real”), keep a history so today’s price isn’t floating in a vacuum, and interrupt me only when the answer flips from wait to buy. Not another wishlist. A watchdog with judgment.

That’s how PricePilot started.

## Vision

The vision is simple: price anxiety shouldn’t require a second job.

Most “alerts” only ask whether a number crossed a line you typed once and forgot about. That’s not how real buying decisions work. The same $379 can be a win or a trap depending on history, the other store selling the same kit, and whether you usually wait for deeper cuts.

PricePilot’s north star is a **judgment layer on top of tracking** — an assistant that owns the weekly re-check ritual and only interrupts when acting is smarter than waiting. Private to you. Automatic when you’re busy. Honest when it can’t read a public price.

## What the App Does

PricePilot is a personal price-drop watchdog.

You paste a product URL and say what you want in plain English — *“alert me under $250”* or *“tell me when it’s a good deal.”* Amazon Nova turns that into a structured target. The app fetches the page, extracts what you’d actually pay, stores history, and returns a **Buy Now** or **Wait** verdict with a reason and confidence. When a watch newly becomes a real buy, it can email you.

In practice:

1. Sign in and add a watch (link + plain-English intent).
2. The card appears immediately, then fills in as the background checker reads the page.
3. You see title, price, sparkline, and the verdict on the Market Watch dashboard.
4. **Add store to compare** attaches another retailer’s URL to the same watch; best price wins.
5. **I bought it** / **Skip** updates per-user memory so later advice tracks how you actually shop.
6. EventBridge keeps checking on a schedule so the chore stays done even when you forget the tab.

One job: replace blind refreshing with a decision you can trust.

## How You Built It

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

## AWS Services Used

| Service | Role in PricePilot |
| --- | --- |
| **Amazon Bedrock (Amazon Nova Lite)** | Parses plain-English targets, extracts title/price from pages, returns Buy Now / Wait + confidence + reason, rewrites per-user memory |
| **AWS Lambda (`api`)** | Dashboard backend — watches, compare URLs, decisions, memory; queues long scrapes off the request path |
| **AWS Lambda (`checker`)** | Agent worker — re-fetches sources, updates history, asks Nova for verdicts, emails via SES on a new Buy |
| **Amazon EventBridge Scheduler** | Fires `checker` on a schedule so watches update when nobody is online |
| **Amazon DynamoDB** | Watches, multi-store sources, price history, memory profiles |
| **Amazon Cognito** | Sign-up / sign-in; JWT authorizer so each user’s data stays private |
| **Amazon API Gateway (HTTP API)** | Authenticated REST API for the Market Watch UI |
| **Amazon SES** | Deal-alert email when a watch newly becomes Buy |
| **Amazon S3 + CloudFront** | Static app asset hosting path |
| **AWS SAM** | Deploys the stack (roles, tables, functions, API, Cognito, schedule) as one template |

## Architecture Overview

PricePilot is a serverless loop: **authenticate → accept intent → read the product page → judge the deal → remember the user → notify when it matters.** Nova is the judgment layer; the other services are the plumbing.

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

**Interactive path:** Browser → Cognito JWT → API Gateway → `api` Lambda → Nova + DynamoDB. Create watch, add compare store, or **Check now** also async-invokes `checker` so long fetches don’t hit API Gateway’s timeout.

**Automatic path:** EventBridge Scheduler invokes the same `checker` on a cadence. History grows, verdicts refresh, SES fires only when a watch *newly* becomes worth buying.

### How the agent is triggered

The “agent” is the `checker` Lambda (with Nova inside it). Two triggers:

1. **On demand** — `api` invokes `checker` asynchronously after watch create / add-source / check-now.
2. **On a schedule** — EventBridge Scheduler (`rate(1 day)` by default) targets `checker` directly.

That dual path keeps demos snappy and the weekly chore solved when you forget the app exists.

*(Diagram image for upload: `docs/pricepilot-architecture.png` in the repo.)*

## What You Learned

The useful lesson wasn’t “LLMs can read HTML.” It was **where** to put the model so the rest of the system stays boring and reliable: structured extraction, structured judgment, short memory — then ordinary AWS machinery for schedule, storage, auth, and email.

I also learned that shipping a weekend app is mostly debugging the seams: CORS, timeouts, anti-bot pages, SES sandbox limits, and the gap between a CLI invoke that returns 200 and a browser session that still can’t call the API. Those seams are the difference between a demo and something you can actually hand to someone.

PricePilot didn’t need ten features. It needed one annoying weekly ritual — re-checking prices without context — to finally have an owner that isn’t me.

## Link to App or Repo

- **Live app:** https://priceplot.netlify.app  
- **Public GitHub repo:** https://github.com/sivaabishikth2025-byte/pricepilot  

Sign up on the live app, paste a product URL, set a target in plain English, optionally add a second store to compare, and use **Check now** to watch the history and verdict update.
