# Winter Hacks demo guide

Aim for 2 minutes 45 seconds. Rehearse with the local sample event first. For the submission, use an AWS deployment, a fresh organiser profile and made-up data. Check the [official Winter Hacks rules](https://www.wemakedevs.org/aws/winter/rules) before recording.

| Time | Show | Suggested narration |
| --- | --- | --- |
| 0:00–0:18 | Wedding overview | “We have 500 guests, three hours and a lawn threatened by heavy winter rain. Our backup hall seats only 350. What else breaks if we move everyone inside?” |
| 0:18–0:37 | Select Seating in the graph, then open the report | “Each arrangement knows what depends on it. A venue change reaches guests, parking, catering and even the power supply.” |
| 0:37–0:55 | Report heavy rainfall, inspect the impact | “Ripple follows these links and flags the conflicts. The team still sees the original plan while we work.” |
| 0:55–1:17 | Compare plans and show the source label | “The planner works from options we can actually book. It compares time, cost, risk and the number of guests whose plans would change.” |
| 1:17–1:38 | Open the indoor plan’s validation checks and the revised option | “A cheap move can still leave 150 people outside. This capacity check blocks approval. Ripple tests a revision with extra indoor space.” |
| 1:38–2:00 | Approve an eligible option | “I can prioritise cost or comfort. Approval saves a new version and updates the affected teams’ assignments.” |
| 2:00–2:20 | Open the scoped catering portal and accept. Show the updated response in the organiser view. | “The caterer returns to the same private link. They can accept, ask for help or report an issue that triggers another assessment.” |
| 2:20–2:45 | Show the AWS deployment and actual execution evidence | “The API stores event revisions in DynamoDB. Step Functions invokes our planning and validation Lambda. Here are the AWS services that handled this change.” |

Only attribute recommendations to Bedrock when the planner shows **Amazon Bedrock**. On AWS, prices and wording can vary within the available packages. A fallback to the local catalogue is labelled in the application. Use the DynamoDB item’s revision, a Lambda invocation or a CloudWatch metric from your own deployment as evidence. Allow for metric delays. Keep tokens, links, account identifiers and credentials out of the recording.

## Draft submission write-up

A venue change during a winter wedding creates work for many teams. At a 500-person celebration, moving guests to a 350-seat hall leaves a 150-seat shortfall before anyone has moved a table.

Ripple represents the event as a graph. When an organiser reports a change, it finds dependent arrangements, compares recovery options and checks capacity, budget, timing, resources, vendor availability, accessibility and dependencies. Only a plan that passes every check can be approved. Vendors receive updated assignments through private links, and each response becomes part of the event history.

The AWS deployment uses Amplify Hosting, Cognito, API Gateway and Lambda. Step Functions coordinates planning and validation. Amazon Bedrock can rank eligible venue packages, explain trade-offs and recommend a revision. DynamoDB stores event state, S3 holds event documents, and EventBridge schedules weather checks that can trigger SNS alerts.

## Before submission

- Verify student eligibility, registration, the build window and the deadline on the official event pages.
- Include a public source repository with the project files, credits and licences. Exclude local data, secrets, access links and generated credentials.
- Upload a public or unlisted YouTube demo **under three minutes** that shows actual AWS usage. Verify the link from a signed-out browser.
- Adapt the write-up to your real deployment and results. Disclose assistance from OpenAI Codex for implementation, tests and documentation, and OpenAI image generation for the wedding banner. Add any other tools or third-party materials you use.
