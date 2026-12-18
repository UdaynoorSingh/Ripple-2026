# Ripple judge walkthrough

**Target length · 2 minutes 40 seconds**

A 5°C cold wave hits a wedding just before arrivals. The organiser must prioritise 23 guests, decide whether to move everyone inside and tell each affected person where to go.

The [Winter Hacks judging criteria](https://www.wemakedevs.org/aws/winter) cover impact, AWS use, usability, execution and the recorded demo. Local AWS open-source tools count. The [submission rules](https://www.wemakedevs.org/aws/winter/rules) describe the repository, write-up, disclosure and video requirements.

## Prepare a separate local event

Use fictional data. In a **new PowerShell window** at the repository root, run the following commands. The unique database keeps rehearsals separate from the existing wedding.

```powershell
$env:RIPPLE_DB = Join-Path $env:TEMP ("ripple-demo-" + [guid]::NewGuid().ToString("N") + ".sqlite3")
py run.py --port 3010
```

Open [the separate event](http://127.0.0.1:3010/). Use the freshly seeded event for the figures below. Keep the sample forecast in place. Use **Open guest pass** on the demo computer. A phone would need a deployment it can reach.

## Record one complete decision

| Time | Show | Explain |
| --- | --- | --- |
| 0:00–0:20 | Overview and the winter outlook | Of 300 guests, 120 are seated outdoors. The estimate uses sample weather. The organiser needs to know who to move and how much it costs. |
| 0:20–0:45 | Select **Cold wave 5°C** | Preview both strategies while version 1 remains unchanged. Minimum-Churn moves 23 people for ₹8,300. Zero-Cold-Risk moves 120 for ₹18,000. |
| 0:45–1:05 | Select **Zero-Cold-Risk** | The extra ₹9,700 brings 97 more people inside. Show the seven checks, remaining reserve and bilingual draft for G001. The comfort score is a model estimate. |
| 1:05–1:30 | Scroll to **Council activity** and show the runtime labels | AWS Strands SDK runs the risk tool, two solver calls and the communications tool locally. Python checks feasibility. The demo does not call Bedrock. |
| 1:30–1:50 | **Use this report** → **Approve plan** → **Confirm approval** | The organiser commits version 2. Verify ₹1,02,000 remains. Local mode saves assignments without messaging anyone externally. |
| 1:50–2:20 | **Guest Arrivals** → **G003** → **Open guest pass** | Show the actual indoor table and updated instructions. Tap **Need Assistance** before checking in. The organiser sees the request without counting a new arrival. |
| 2:20–2:40 | Return to Overview, refresh if needed and select **View requests** | G003 opens directly. Resolve the request. End on the outcome. The organiser made one decision and the guest received a usable assignment. |

For a second example outside the recording, try **caterer van stuck 40 min, 15 early guests** on a fresh sample. The parser counts 15 extra RSVPs. Read [the expected comparison](VERIFICATION.md) before presenting.

## Submission checks

- Follow the [official submission instructions](https://www.wemakedevs.org/aws/winter/rules). Keep the recorded video under three minutes, show where AWS fits, and check that the repository and video open without your login.
- Include [AI tool disclosures](CREDITS.md) in the project write-up. Keep credentials, databases, personal information, private links and real QR codes out of the repository and video.
- Only describe cloud services as live after checking them in your own [AWS deployment](AWS.md). Use the local runtime label and actual tool results for a local recording.
