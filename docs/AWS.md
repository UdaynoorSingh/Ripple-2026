# Deploy Ripple on AWS (`ap-south-1`)

Ripple supports two execution modes controlled by `APP_MODE` (`local` vs `aws`, also compatible with `RIPPLE_MODE`):
- **`APP_MODE=local`**: SQLite CAS store + local Strands deterministic triage + offline/Open-Meteo weather fallback.
- **`APP_MODE=aws`**: Amazon DynamoDB (`RippleStateTable`), AWS Lambda + API Gateway HTTP API, AWS Step Functions (`RippleApprovalFlow` with `.waitForTaskToken`), Amazon SNS, Amazon S3, and AWS Strands Agents SDK on Amazon Bedrock.

## 1. Prerequisites

- AWS CLI v2 & AWS SAM CLI installed and configured (`aws sts get-caller-identity`).
- Python 3.12 (`sam build`) and Node.js 22/24 (`npm`).
- Bedrock model access enabled in **`ap-south-1`** (Mumbai) for `amazon.nova-lite-v1:0` (or override `BedrockModelId`).

## 2. Build and Deploy (`ap-south-1`)

```sh
sam validate --lint --region ap-south-1
sam build
sam deploy --guided --region ap-south-1 --capabilities CAPABILITY_IAM
```

Suggested guided answers:
- **Stack Name:** `ripple-winter-hacks`
- **AWS Region:** `ap-south-1`
- **Confirm changes before deploy:** `Y`
- **Allow SAM CLI IAM role creation:** `Y`

Inspect the deployed stack outputs:

```sh
aws cloudformation describe-stacks --stack-name ripple-winter-hacks --region ap-south-1 --query 'Stacks[0].Outputs' --output table
```

## 3. Publish Frontend (Amplify Hosting)

```sh
python scripts/deploy_web.py --stack ripple-winter-hacks --region ap-south-1 --deploy
```

Or connect your Git repository to AWS Amplify using `amplify.yml` and set the 4 stack-output environment variables:
- `NEXT_PUBLIC_API_URL` (`ApiUrl`)
- `NEXT_PUBLIC_USER_POOL_ID` (`UserPoolId`)
- `NEXT_PUBLIC_CLIENT_ID` (`ClientId`)
- `NEXT_PUBLIC_AWS_REGION` (`ap-south-1`)

## 4. Live AWS Console Proof Checklist (For 2:45 Demo)

1. **AWS Step Functions (`RippleApprovalFlow`):**
   - Select **Cold wave 5°C**, choose **Zero-Cold-Risk**, then **Use this report**. A preview alone leaves the approval workflow untouched.
   - Open Step Functions in `ap-south-1` → click the running execution → show `AwaitOrganizerApproval` paused at `.waitForTaskToken`.
   - Click **Approve & Broadcast via SNS** in Ripple (`POST /api/approve/{plan_id}`) → refresh Step Functions to show `SendTaskSuccess` and `BroadcastConfirmation` turning green.
2. **Amazon DynamoDB (`RippleStateTable`):**
   - Show the single-table item with incremented `revision`, compressed 300-guest state, and `ConditionExpression` optimistic locking.
3. **Amazon S3 & SNS:**
   - For a first approval of Zero-Cold-Risk, show `manifest-v2-zero_cold_risk.json` under `*/manifests/`. Keep guest data and private pass links off screen.
   - Show SNS topic delivery metrics / email alert from `Notifications`.
4. **Amazon CloudWatch Logs:**
   - Show `/aws/lambda/<ApiFunction>` and `/aws/lambda/<PlannerFunction>` logs confirming deterministic solve latency and Strands Agent execution.

## Clean Up

```sh
sam delete --stack-name ripple-winter-hacks --region ap-south-1
```
