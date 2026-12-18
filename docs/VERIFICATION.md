# Ripple upgrade progress

**18 December 2026 · Team_Forge (TNHD25)**

The local wedding demo runs at [127.0.0.1:3000](http://127.0.0.1:3000/). The approved event starts with 300 guests. The local server does not contact Bedrock, Step Functions or SNS.

## What changed

| Area | Uploaded project | Current build |
| --- | --- | --- |
| Forecast | Temperature, precipitation and weather code | Dew point and humidity, four arrival-leg estimates, zone scores, model ranges, source and age |
| Recovery | One triage wrapper and a catalogue of plans | Forecaster, Optimizer and Comms roles. Both policy plans and the original catalogue remain available for structured disruptions |
| Reporting | Structured forms and demo triggers | Incident text, optional browser dictation and simultaneous guest, vendor and timeline changes |
| Review | Default recommendation and generic tool trace | Two selectable plans, seven checks, live local progress steps, changed assignments and bilingual drafts for each choice |
| Approval | Catalogue plan ID and a workflow token tied to a plan name | Variant or old ID, independent recheck, workflow key per analysis, updated guest passes and vendor assignments |
| Scheduling | Event history and plan diffs | Interactive timeline, stage-specific delay previews, critical path buffers and next-day times |
| Navigation | Arrangement graph and guest list | Shortest dependency paths in both directions, mobile shortcuts and keyboard search for pages and guest passes |
| Quality checks | 48 backend tests and a frontend build | 94 backend tests, 11 frontend tests, TypeScript, ESLint, static export and browser checks |

## User and judge review

| User problem | Change | What to verify |
| --- | --- | --- |
| A demo click can replace an unfinished incident | Quick scenarios run as previews. Typed and structured reports also preview if a report exists. Vendor issues are logged without erasing a pending decision. | Preview +25 VIPs, choose **Keep current report**, then reload. |
| The organiser cannot tell who benefits from a larger spend | Compare new seats, existing guests moved, people left outside, comfort, cost and remaining reserve. | Select each option and inspect the summary below the two cards. |
| A judge cannot tell which tools ran | New local analyses show four AWS Strands SDK invocations with their durations. The solver checks both options and computes eligibility. | Run a fresh scenario. Previously saved traces keep their original runtime labels. |
| A pass can show the wrong guest or imply unsupported access | An actual QR carries the selected guest’s URL. The pass shows the current table, all six tasks and the actual near-exit status. Cloud passes are signed, scoped and revocable. | Select G003 and open the standalone pass. |
| A guest needs help before arrival | Assistance and check-in are independent. The notifications panel and Overview open the first outstanding request. Repeated taps do not duplicate alerts. | Request help first, then check in and resolve the request. |
| A restore can lose arrivals or ignore current conditions | Restore rechecks seating without silently repairing it. It preserves active attendance and blocks losing checked-in guests, open requests and exposure below the 8°C threshold. | Verify the two restore outcomes below. |
| Repeated dashboard refreshes transfer an entire wedding | An unchanged revision returns forecast risk and age only. Polling pauses in hidden tabs. | On the saved proposal, one response fell from 322,324 to 933 bytes, about 99.7% smaller. Latency and compute were outside this measurement. |

## Cold wave comparison

On a fresh local sample, choose **Cold wave 5°C**. No plans have been committed at this point.

| Metric | Minimum-Churn | Zero-Cold-Risk |
| --- | ---: | ---: |
| Existing guests moved inside | 23 | 120 |
| Guests still outside | 97 | 0 |
| Additional spend | ₹8,300 | ₹18,000 |
| Remaining reserve | ₹1,11,700 | ₹1,02,000 |
| Model comfort | 66.9 / 100 | 88.2 / 100 |
| Validation | 7 of 7 | 7 of 7 |

The organiser can see what the additional ₹9,700 buys. Another 97 guests move indoors. The scenario is synthetic, so these are model outputs for the example wedding.

## Catering delay comparison

On a fresh offline wedding, enter **caterer van stuck 40 min, 15 early guests**. The parser treats the 15 as additional RSVPs. Both plans delay dinner to 19:40 IST and departure to 21:10 IST. Neither changes the original five pickups.

| Metric | Minimum-Churn | Zero-Cold-Risk |
| --- | ---: | ---: |
| New or moved seats | 15 | 135 |
| Unchanged seats | 300 | 180 |
| Largest timeline shift | 40 min | 40 min |
| Comfort at the sample 11°C | 74.8 / 100 | 92 / 100 |
| Additional spend | ₹17,150 | ₹67,150 |
| Heated Annex-C | Closed | Open |
| Violations | 0 | 0 |

The second plan spends ₹50,000 more to move the 120 lawn guests inside. Select it to preview Dadi Maa’s English and Hindi note. Closing the drawer leaves the report pending. Only the final confirmation changes the approved event.

## Verification record

| Check | Result |
| --- | --- |
| Backend | 94 passed on Python 3.13. One Mangum event-loop deprecation warning. All 48 original tests retained |
| Frontend | ESLint with zero warnings, TypeScript and Next.js production build passed. The static export includes the overview and guest pass |
| Automated frontend checks | Nine [algorithm tests](ALGORITHMS.md) and two QR round trips passed. Python dependency checks and an npm lockfile dry run passed |
| Schedule | Checked all 1,086 combinations of six stages and 0–180 minutes in the frontend tests. In a separate local browser event, approving a 60-minute dinner delay updated the version 2 guest pass to 20:00 dinner and 21:30 departure |
| Search and trace | Keyboard search opened G003 from partial names. The venue to food counters trace had two links. A reverse trace from the leaf reached two arrangements |
| Organiser | Used a separate local event for preview, replacement cancellation, seven checks, approval, fallback catalogue sorting, blocked approval, adding an arrangement and vendor response and revocation |
| Guest | G003 opened the correct standalone pass. Assistance kept attendance at 120. Check-in changed it to 121. The organiser resolved the request |
| Restore | In the rainfall run, version 3 retained 121 arrivals, one outstanding request and ₹95,000. A separate 5°C restore was disabled because 23 vulnerable guests would have returned outdoors |
| Display | All eight organiser pages fit at 320 px in a browser viewport. Checked 390 px, desktop, the guest pass and the narrow in-app panel. The standalone browser script was updated and syntax checked. Browser checks above were run interactively on the local website |
| Previously saved report | The 40-minute catering report remained pending at version 1. Both plans still passed seven checks |
| Weather | A separate live Open-Meteo request for the seeded Udaipur event returned temperature, humidity and dew point. The local sample was left intact |
| Cloud integration | Local Strands tool calls ran. AWS services and model advice were checked with test doubles. Live AWS deployment, permissions, delivery and latency remain unverified |
| Dictation | Conditional browser control and text fallback implemented. No microphone permission granted or speech recording made |

## Remaining work before production

- The risk model uses hand-set coefficients and assumed 90% uncertainty bands. Calibrate and validate against historical disruptions before using the numeric probabilities operationally.
- Use synthetic data locally. The loopback address works on the same machine. Verify cloud pass issuance, expiry, rotation and physical phone scanning on a reachable HTTPS deployment. Treat pass URLs and QR codes as private.
- SNS carries a plan-level approval notice. Individual bilingual assignments appear on guest passes and vendor portals. Direct SMS and WhatsApp delivery are not configured.
- The parser handles one main vendor, arrival leg, zone and timeline cue at a time. Confirm extracted fields before approval. Available near-exit seats are prioritised but cannot be guaranteed.
- Local council updates stream as steps finish. AWS uses a complete JSON response. Validate API Gateway latency and end-to-end callbacks in the intended AWS account.

See [API examples](API.md), [calculation details](ENGINE.md), [demo steps](DEMO.md) and [AWS setup](AWS.md).
