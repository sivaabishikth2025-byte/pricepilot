"""Create Amplify deployment, upload zip, start job."""
import json
import sys
import urllib.request

import boto3

APP = "d3gdqdt47hbp2y"
BRANCH = "main"
ZIP = r"C:\Users\abhip\pricepilot\frontend-deploy.zip"
REGION = "us-east-1"

client = boto3.client("amplify", region_name=REGION)
dep = client.create_deployment(appId=APP, branchName=BRANCH)
upload_url = dep.get("zipUploadUrl") or dep.get("uploadUrl")
job_id = dep["jobId"]
print(f"jobId={job_id}")
if not upload_url:
    raise SystemExit(f"No upload URL in response: {list(dep.keys())}")

with open(ZIP, "rb") as f:
    data = f.read()

req = urllib.request.Request(
    upload_url, data=data, method="PUT",
    headers={"Content-Type": "application/zip"},
)
with urllib.request.urlopen(req, timeout=60) as resp:
    print(f"upload status={resp.status}")

started = client.start_deployment(appId=APP, branchName=BRANCH, jobId=job_id)
print(json.dumps(started["jobSummary"], default=str))
print(job_id)
