# Deploy Ripple on AWS

The local demo runs without an AWS account. This guide provisions a separate cloud installation with its own event data. Use a sandbox account, synthetic event details and a spending alert. Hosting, forecast checks, model calls, storage and requests can incur charges. The hosted sign-in page is public. Organiser records require Cognito, and each vendor page requires a valid link.

## What runs where

| Component | Responsibility |
| --- | --- |
| Amplify Hosting | Serves the static Next.js export. The browser holds only public app identifiers and the signed-in user's session. |
| Cognito + API Gateway HTTP API | An administrator creates organisers. The API validates Cognito JWTs on organiser routes. Only `/api/portal/{token}` bypasses Cognito, and the backend checks the bearer link on every request. |
| API Lambda + DynamoDB | Stores one event per Cognito user, including version snapshots, hashed vendor tokens and responses. Conditional writes prevent one organiser session from overwriting a concurrent change. |
| Step Functions Express + planner Lambda | Runs the synchronous `PlanRecovery` and `ValidatePlans` tasks. The planner can call Bedrock Converse. Python checks hard constraints before approval. |
| EventBridge + SNS | A scheduled Lambda checks Open-Meteo forecasts every 30 minutes. The shared topic delivers generic alerts to subscribers. Vendor links are shared separately by the organiser. |
| S3 | Stores private PDF, JPEG and PNG documents. The API checks ownership and transfers the bytes. |

## 1. Check the account and model

Use Python 3.12, Node.js 22 or 24 with npm, an up-to-date [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) and the [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html). Run the commands from the project root. Activate the Python environment used for Ripple or run `python -m pip install -r backend/requirements.txt` in a fresh virtual environment.

Choose a profile using AWS CLI sign-in or `AWS_PROFILE`. The deployment identity needs permission to provision the resources in `template.yaml`, including IAM execution roles, and to publish an Amplify deployment. Keep AWS credentials out of the project and the browser bundle.

```sh
aws sts get-caller-identity
aws bedrock get-foundation-model --region us-east-1 --model-identifier amazon.nova-lite-v1:0
```

The [Amazon Nova Lite model card](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-lite.html) lists Converse and in-region inference in Northern Virginia. The example uses `us-east-1` because Mumbai (`ap-south-1`) requires cross-region inference for this model. Confirm availability, on-demand inference and access in the [Bedrock model catalogue](https://docs.aws.amazon.com/bedrock/latest/userguide/models-supported.html) for your region. Listing a model alone does not prove you can invoke it. Test a short prompt in the Bedrock playground before a live demo. This can incur a model charge. To switch, pass `--parameter-overrides BedrockModelId=YOUR_MODEL_ID` to the deploy command. Use a regional foundation model with Converse support. Cross-region inference profiles require different IAM resources.

## 2. Build and deploy the stack

```sh
sam validate --lint --region us-east-1
sam build
sam deploy --stack-name ripple --region us-east-1 --resolve-s3 --capabilities CAPABILITY_IAM --confirm-changeset
aws cloudformation describe-stacks --stack-name ripple --region us-east-1 --query 'Stacks[0].Outputs' --output table
```

Review the change set before approving. If your machine lacks a compatible Python runtime or Linux wheels, use `sam build --use-container` with Docker. SAM packages the entire `backend/` directory, so keep credentials, virtual environments, local databases and uploads outside it. The code uses `.ripple/` for local data.

The stack provisions an empty Amplify app and a `main` branch. Its exact origin is the API's default CORS allowlist. To disable scheduled checks, include `WeatherSchedule=DISABLED` under `--parameter-overrides`. Manual weather refresh still works.

## 3. Publish the web app

```sh
python scripts/deploy_web.py --stack ripple --region us-east-1 --deploy
```

This reads CloudFormation outputs, builds in a temporary folder with `npm ci` and `npm run build`, and uploads the contents of `frontend/out` to Amplify. It waits for a successful deployment before printing the URL. Omit `--deploy` for a build check that only reads stack outputs and discards the archive. If you change the stack name or region, use the same values throughout this guide.

For Git-based hosting instead, use the included `amplify.yml` at the repository root with a static Amplify project. The public build variables map to stack outputs as follows.

| Build variable | Value |
| --- | --- |
| `NEXT_PUBLIC_API_URL` | `ApiUrl` without a path, trailing slash or `/api` |
| `NEXT_PUBLIC_USER_POOL_ID` | `UserPoolId` |
| `NEXT_PUBLIC_CLIENT_ID` | `ClientId` |
| `NEXT_PUBLIC_AWS_REGION` | Deployment region, for example `us-east-1` |

For an alternate hosting origin, redeploy the API stack with `--parameter-overrides WebOrigin=https://YOUR-EXACT-HOST`. This replaces the default allowed web origin. Rebuild the frontend after changing any public variable. Never place an AWS key, password or vendor token into a `NEXT_PUBLIC_*` variable.

## 4. Create an organiser and check the demo

1. Open Cognito in the stack region, select the pool from `UserPoolId`, then choose **Users → Create user**. Select username sign-in, skip sending an invitation and set a temporary password. Use at least 12 characters including uppercase, lowercase, a number and a symbol. A temporary password expires after two days.
2. Visit `WebUrl`, sign in and set a new password. An organiser's first request creates the sample wedding. Opening `ApiUrl/api/state` without a JWT should return HTTP 401.
3. Report heavy rain and check the planner source. A successful Bedrock response is distinguished from local rules. Verify that a 350-seat room fails for 500 guests. Approve an eligible option, issue a vendor link and open it in a private window. Confirm the response in the organiser's session, revoke the link and check that it stops working.
4. In the AWS console, look for Step Functions execution metrics on `WorkflowArn`, Bedrock invocation metrics and a changed item revision in `EventTable`. Express workflows use CloudWatch metrics. Execution data logging is disabled to avoid retaining event contents in logs. Allow time for metric delivery.
5. Optionally subscribe an authorised recipient to `NotificationsTopicArn` in SNS and confirm the subscription. This topic spans all organisers and contains generic alerts. The stack creates no subscriptions by default.

## Limits and troubleshooting

- A planner fallback can indicate an unavailable model, an incompatible response or a timeout. Inspect Lambda logs and Step Functions metrics before claiming a live AI run. HTTP API requests have a short integration timeout. The workflow budget is 23 seconds. A vendor-reported issue uses the local rules so a public link cannot spend model tokens.
- A browser CORS error usually means the site origin differs from the configured address. Keep the API and pool in the same region and allow the exact site origin. Sign out after changing users on shared devices.
- Forecasts cover Indian cities and the current day through the next 15 days. The city and coordinates go to [Open-Meteo](https://open-meteo.com/). Keep the demo forecast label visible until a live check succeeds.
- The DynamoDB aggregate has a 390,000-byte compressed cap. Step Functions accepts at most 256 KiB per input or output. Use modest graphs and event histories. Document uploads have a 3 MiB file limit. The scheduled scan is intended for a small demo.
- Treat vendor links as secrets. Avoid publishing links, raw API paths or session tokens in recordings and logs. Rotate any link that was shared accidentally. Before production use, review account recovery, MFA, traffic controls, backups and personal data handling.

## Clean up

Record `EventTable` and `DocumentsBucket` from the stack outputs. When you are finished and no longer need this installation, run the interactive command below and review its prompts.

```sh
sam delete --stack-name ripple --region us-east-1
```

This removes the app, authentication pool, scheduled checks and other stack resources. The template retains event data in DynamoDB and files in S3 on stack deletion. They can continue to incur charges. Back up anything needed, then delete the retained table and empty and delete the retained bucket from their service consoles when appropriate. A new stack will use fresh data and Cognito identities.
