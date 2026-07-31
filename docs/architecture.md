# PricePilot — Architecture

A copy-paste **Mermaid** diagram for your Builder Center article (GitHub and most
Markdown viewers render it automatically).

```mermaid
flowchart TD
    U[User's Browser<br/>PricePilot Dashboard]

    subgraph Hosting["Static hosting (HTTPS)"]
        CF[Amazon CloudFront]
        S3[(Amazon S3<br/>dashboard files)]
        CF --- S3
    end

    COG[Amazon Cognito<br/>Hosted UI + JWT]
    APIGW[Amazon API Gateway<br/>HTTP API + JWT authorizer]
    APIFN[AWS Lambda: api]
    SCHED[Amazon EventBridge<br/>Scheduler - daily]
    CHKFN[AWS Lambda: checker]
    BR[Amazon Bedrock<br/>Amazon Nova Lite]
    DDB[(Amazon DynamoDB<br/>watches + per-user memory)]
    SES[Amazon SES<br/>deal-alert email]

    U -->|load app| CF
    U -->|sign in| COG
    U -->|id_token| APIGW
    APIGW --> APIFN
    APIFN -->|parse intent, read page,<br/>deal verdict| BR
    APIFN -->|watches + memory| DDB

    SCHED -->|trigger| CHKFN
    CHKFN -->|fresh verdicts| BR
    CHKFN -->|update history/memory| DDB
    CHKFN -->|"Buy Now" alert| SES
    SES -->|email| U
```

## Request paths

**Interactive (user adds / checks a watch):**
`Browser → Cognito (sign in) → API Gateway (JWT) → api Lambda → Nova + DynamoDB`

**Automatic (runs on its own):**
`EventBridge Scheduler → checker Lambda → Nova + DynamoDB → SES → your inbox`

## Why each service

| Service | Why it's here |
| --- | --- |
| Amazon Bedrock (Nova Lite) | Reads any store page + makes the personalized Buy/Wait call |
| AWS Lambda ×2 | `api` serves the dashboard; `checker` runs the scheduled sweep |
| EventBridge Scheduler | Makes it a hands-off automation, not a manual tool |
| DynamoDB | Per-user watches, price history, and memory |
| Amazon SES | Sends deal alerts |
| Amazon Cognito | Per-user accounts so memory stays private |
| API Gateway (HTTP API) | Authenticated endpoints |
| S3 + CloudFront | HTTPS static hosting for the dashboard |
