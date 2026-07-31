# PricePilot — your AI price-drop watchdog

PricePilot watches products for you and tells you **when to actually buy**. You paste a link and
say what you want in plain English (*"alert me under $250"*); a scheduled AWS Lambda re-checks the
price across stores every day, **Amazon Nova (via Amazon Bedrock)** reads each page and returns a
personalized **Buy Now / Wait** verdict using **per-user memory** of how you like to shop, and
**Amazon SES** emails you the moment something becomes a genuinely good deal.

Built for the AWS Builder Center Weekend Challenge — "turn one annoying task into an app."

---

## Features

- **Natural-language setup** — paste a URL + *"alert me under $250"*; Nova sets the target.
- **Works on (almost) any store** — Nova reads the fetched page to extract name, price, and image (no brittle per-site scraper).
- **Smart Buy Now / Wait verdict** — Nova weighs price history *and your personal memory* and explains why, with a confidence level.
- **Compare across stores** — track the same item at multiple retailers; PricePilot surfaces the best price.
- **Per-user memory** — it remembers your budget sensitivity, categories, and past buy/skip decisions, and gets more personal over time.
- **Runs on its own** — Amazon EventBridge Scheduler triggers the daily sweep; alerts arrive by email.

## Architecture

```
                 ┌──────────────────────────── CloudFront + S3 (dashboard) ───────────────────────────┐
Browser ──sign in─┤  Amazon Cognito (Hosted UI)                                                        │
        │         └────────────────────────────────────────────────────────────────────────────────────┘
        │  JWT (id_token)
        ▼
Amazon API Gateway (HTTP API, Cognito JWT authorizer)
        │
        ▼
AWS Lambda: api ──► Amazon Bedrock (Nova)   [parse intent, read pages, deal verdict]
        │        ──► Amazon DynamoDB          [watches + per-user memory]
        │
Amazon EventBridge Scheduler ──(daily)──► AWS Lambda: checker
                                                │
                                                ├─► Bedrock (Nova)  [fresh verdicts]
                                                ├─► DynamoDB        [update history/memory]
                                                └─► Amazon SES      [deal-alert emails]
```

### AWS services used
| Service | Role |
| --- | --- |
| **Amazon Bedrock (Amazon Nova Lite)** | NL target parsing, any-store extraction, Buy/Wait verdicts |
| **AWS Lambda** | `api` (dashboard backend) + `checker` (scheduled sweep) |
| **Amazon EventBridge Scheduler** | triggers the checker automatically |
| **Amazon DynamoDB** | per-user watches, price history, and memory profile |
| **Amazon SES** | deal-alert emails |
| **Amazon Cognito** | per-user accounts (Hosted UI + JWT) |
| **Amazon API Gateway (HTTP API)** | public, authenticated endpoints |
| **Amazon S3 + CloudFront** | hosts the static dashboard over HTTPS |
| **AWS SAM / CloudFormation** | infrastructure as code |

All services fit within the AWS Free Tier for low-volume use.

---

## Project layout

```
pricepilot/
├─ template.yaml            # SAM: all AWS infrastructure
├─ samconfig.toml           # deploy defaults
├─ app/                     # Lambda code (single CodeUri, two handlers)
│  ├─ api.py                # HTTP API handler
│  ├─ checker.py            # scheduled sweep handler
│  └─ common/               # shared modules
│     ├─ bedrock.py         # Amazon Nova calls
│     ├─ fetch.py           # fetch + clean product pages (stdlib only)
│     ├─ db.py              # DynamoDB access
│     ├─ memory.py          # per-user memory
│     └─ watcher.py         # create/refresh watch lifecycle
├─ frontend/                # static dashboard (vanilla JS)
│  ├─ index.html
│  ├─ app.js
│  ├─ styles.css
│  └─ config.js             # fill in after deploy
└─ events/                  # sample events for `sam local invoke`
```

---

## Prerequisites

- AWS account + [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) configured (`aws configure`).
- [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html).
- Python 3.12.
- **Amazon Bedrock model access for Amazon Nova enabled** in your region.

### 1. Enable Amazon Nova in Bedrock (one-time)
1. Open the **Amazon Bedrock** console (use `us-east-1`).
2. **Model access → Manage model access**.
3. Enable **Amazon → Nova Lite**. Save (granted within ~a minute).

### 2. Verify an SES sender (for email alerts)
In the **Amazon SES** console, verify a "From" address (and, while your account is in the SES
sandbox, verify the recipient address too). You'll pass this as `SenderEmail` at deploy time.

---

## Deploy

```bash
sam build
sam deploy --guided --parameter-overrides SenderEmail=you@yourdomain.com
```

Accept the defaults and approve IAM role creation. Note these **Outputs**:
`ApiBaseUrl`, `DashboardUrl`, `SiteBucketName`, `UserPoolClientId`, `HostedUiDomain`.

### Publish the dashboard
1. Edit `frontend/config.js` and fill in `apiBaseUrl`, `hostedUiDomain`, and `userPoolClientId`
   from the deploy Outputs.
2. Upload the frontend to the site bucket:

```bash
aws s3 sync frontend/ s3://<SiteBucketName>/ --delete
```

3. Open `DashboardUrl` in your browser, sign up, and start adding watches.

> The Cognito Hosted UI already allows the CloudFront URL and `http://localhost:8000` as callbacks,
> so you can also test locally with `python -m http.server 8000` from the `frontend/` folder.

---

## Try it end to end

1. Sign in on the dashboard.
2. Paste a product URL and type *"alert me under $250"*, then **Watch it**.
3. Click **Check now** to force an immediate re-check (great for demos) — you'll see the price
   history sparkline grow and the Buy/Wait verdict update.
4. Click **I bought it** or **Skip** — watch the "What PricePilot remembers about you" panel evolve.
5. The scheduled checker runs daily on its own and emails you via SES when a genuine deal appears.

### Test the backend without the UI
```bash
sam local invoke ApiFunction -e events/sample-create-watch.json
sam local invoke CheckerFunction -e events/sample-checker.json
```

---

## Cost & notes

- Designed for the Free Tier; Nova Lite calls cost a fraction of a cent per document.
- Page fetching uses only the Python standard library, so there's no Lambda build step.
- Some retailers block server-side fetches or render prices with JavaScript; for those, add a
  different store URL or the retailer's printable/mobile page. Nova handles the parsing of whatever
  HTML is returned.
