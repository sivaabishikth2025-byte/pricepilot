# Weekend Annoying Task Challenge: PricePilot

> **Tag:** `#productivity` (also add `apps` if you submit under the original T&C wording)
>
> **Title options** — use whichever matches the version of the rules you're submitting under:
> - "Weekend Annoying Task Challenge: PricePilot"
> - "Weekend Challenge: Turn One Annoying Task Into an App: PricePilot"

---

## Vision & What the App Does

Every week I do the same small, joyless dance: open five product pages, eyeball whether today's
"sale" is actually a good price, half-remember what it cost last month, and either buy too early or
miss the drop entirely. It's a tiny task, but it quietly repeats forever and it costs real money.

**PricePilot** kills that chore. You paste a product link and tell it what you want in plain
English — *"alert me under $250"* or *"tell me when it's a good deal."* From then on it watches the
price for you, every day, on its own. When something is genuinely worth buying, it emails you a
clear verdict: **Buy Now** or **Wait**, with a one-sentence reason and a confidence level.

The important word is *automatically*. PricePilot isn't a calculator you open when you remember to;
it's a background watchdog. Three things make it feel less like a script and more like an assistant:

1. **It reads (almost) any store.** Instead of a fragile, per-site scraper, PricePilot fetches the
   product page and lets **Amazon Nova** read it to pull out the product name, current price, and
   image. Point it at different retailers and it just works.
2. **It judges deals, not just thresholds.** A dumb alert fires the moment a price dips under a
   number. PricePilot looks at the tracked price history and asks Nova whether *this* is actually a
   good moment — e.g. *"$229, lowest in 52 days, buy now"* versus *"hit your target, but it's
   usually ~$40 cheaper on holidays — wait."*
3. **It remembers you.** Each user has a private memory profile. As you add watches and tap "I
   bought it" or "Skip," PricePilot learns your habits (how big a discount you wait for, which
   categories you care about) and folds that into future advice. Over time the verdicts get more
   personal.

You can also track the same item at several stores on one card, and PricePilot surfaces the best
current price so you buy from the right place at the right time.

## How You Built It

I started from the challenge constraint — *one clear job, done well* — and resisted scope creep.
The job: "watch a price and tell me when to buy." Everything else serves that.

The first real decision was extraction. My initial instinct was per-retailer scrapers, but those
break constantly and would've eaten the whole weekend. Handing raw page text to Nova and asking for
structured JSON turned out to be far more robust and let me support many stores with one code path.

The second decision was making it truly automatic. I used **Amazon EventBridge Scheduler** to fire
a `checker` Lambda on a schedule; it sweeps every user's watches, re-checks prices, asks Nova for a
fresh verdict, and sends alerts via **Amazon SES**. A separate `api` Lambda backs the dashboard.

The biggest challenge was reliability: some sites block server-side requests or render prices with
JavaScript. I addressed it by sending a realistic User-Agent, gracefully skipping a source when it
fails (so one bad store doesn't sink the whole watch), and letting users add an alternate store
URL. I also kept the Lambdas dependency-free (Python standard library only) so there's no build
step and cold starts stay quick.

The last piece was memory. I store a short natural-language summary per user in DynamoDB and pass it
to Nova as context on every verdict; after each decision, Nova condenses the new event back into
that summary. It's a lightweight pattern that makes the app feel like it genuinely knows you.

## AWS Services Used / Architecture Overview

- **Amazon Bedrock (Amazon Nova Lite):** natural-language target parsing, any-store price/name
  extraction, and the personalized Buy/Wait verdicts.
- **AWS Lambda:** two functions — `api` (dashboard backend) and `checker` (the scheduled sweep).
- **Amazon EventBridge Scheduler:** triggers the `checker` automatically — this is what makes it a
  hands-off automation rather than a manual tool.
- **Amazon DynamoDB:** stores each user's watches, price history, and memory profile.
- **Amazon SES:** sends the deal-alert emails.
- **Amazon Cognito:** per-user accounts via the Hosted UI, with a JWT authorizer on the API so each
  person's data and memory stay private.
- **Amazon API Gateway (HTTP API):** the authenticated endpoints.
- **Amazon S3 + CloudFront:** host the static dashboard over HTTPS.
- **AWS SAM:** one template deploys the whole stack.

**Flow:** Browser → Cognito sign-in → API Gateway (JWT) → `api` Lambda → Nova + DynamoDB. On a
schedule, EventBridge → `checker` Lambda → Nova + DynamoDB + SES.

## What You Learned

The biggest lesson was that a multimodal LLM can *replace* brittle glue code. Reframing "scrape the
price" as "ask Nova to read the page" removed an entire category of maintenance and made the app
work across sites I never hand-coded for. I also learned how clean the Converse API is for getting
structured JSON back, and how little it takes to add real personalization — a small text "memory"
field plus one extra prompt turns a generic tool into something that adapts per user. On the AWS
side, EventBridge Scheduler + Lambda made "runs on its own" almost trivial, and wiring Cognito's JWT
authorizer straight into an HTTP API meant per-user security with essentially no auth code of my
own. Finally, SAM kept a fairly rich architecture (nine services) reproducible in a single
`sam deploy`.

## Link to App or Repo

- **Live dashboard:** https://dxhalccq20hsa.cloudfront.net
- **Repository:** https://github.com/sivaabishikth2025-byte/pricepilot

> Deployed on AWS (us-east-1). Sign up with an email on the dashboard to try it: add a product URL,
> type a plain-English target like *"alert me under $250"*, and hit **Check now** to see the price
> history and Buy/Wait verdict update live.
