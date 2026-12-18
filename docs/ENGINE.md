# How Ripple makes a recovery decision

The sample wedding has 300 guests, 300 heated seats and 180 outdoor seats. Of those guests, 120 start outdoors. The reserve is ₹1,20,000 and the preparation window is 180 minutes. The price list is illustrative.

## Winter council

1. The Forecaster uses the current Open-Meteo snapshot or an explicit fallback. A logistic estimate combines temperature, dew-point spread, relative humidity, local pickup hour and a route offset. A repeated leg uses its highest wave estimate. Thermal scores use indoor exposure, heater density and proportions of older guests and wheelchair users. A score of 40 or higher is Amber and 70 or higher is Red. Empty zones still show potential risk but do not generate warnings.
2. The Optimizer solves two strategies from the same projected event. Minimum-Churn moves only guests who require reassignment. Zero-Cold-Risk attempts heated seating for everybody with a single optional 60-seat Annex-C. A strategy name is an objective, not a guarantee. The solver blocks insufficient resources, inaccessible routes, excess capacity and invalid dependencies. It prioritises available exit tables without displacing occupants.
3. Comms compares the full seat and shuttle manifest, drafts English and Hindi notices for affected people and records assignments on approval. A changed schedule also appears on the pass. The shared SNS topic receives a plan-level notice. Individual guest messages are never published to that shared topic.

The probability coefficients are assumptions. The 90% bands apply ±1.645 assumed standard deviations to the logit before transforming back to the score scale. Missing measurements widen the model ranges. Historic outcomes are needed to assess calibration. The comfort score is 100 minus guest-weighted thermal risk after seating. Moves include new seats. Delay is the largest ceremony shift and setup minutes are tracked separately.

Locally, the council runs four deterministic Strands SDK tool calls in sequence. It forecasts once, solves twice and drafts communications once. Python compares the outcomes. The trace records the actual runtime and duration for each call. In AWS mode, three optional Bedrock advisers use separate role prompts and read-only tools. The solver controls eligibility and costs. Local mode makes no Bedrock calls. A fresh temperature below 8°C activates the heating rule even if humidity is missing. The comparison uses the unrounded measurement before converting to the event’s integer temperature.

## Example

On a fresh event, report “caterer van stuck 40 min, 15 early guests”. Dinner moves from 19:00 to 19:40. The 30-minute gap after dinner absorbs part of the delay, so departure moves from 21:00 to 21:10. The 15 new arrivals get two vans. The original five pickups stay unchanged.

## Legacy catalogue and approval flow

1. **Project the disruption.** `_impact` in [engine.py](../backend/engine.py) copies the event. It updates guest counts, start times, budget or vendor availability as appropriate. A directed edge means the target depends on the source. Ripple visits each reachable arrangement once in the results, even when multiple paths reach it. The builder rejects cycles and missing endpoints.
2. **Generate alternatives.** The local planner uses three strategies per scenario. On AWS, a Step Functions Express workflow calls the planner Lambda twice. In the first task, `PlanRecovery`, Amazon Bedrock Converse chooses packages, ranks the strategies and writes a brief for each one. A parallel setup package can trade ₹7,500 and a backup crew for a shorter setup. User-entered notes, names, custom labels, contact details and vendor links stay out of the model prompt.
3. **Check feasibility.** In `ValidatePlans`, Python reconstructs costs, equipment, capacities and assignments from the catalogue. All seven checks must pass. A preference affects which option an organiser might choose. It cannot bypass a failed check.
4. **Revise once.** Where a priced remedy exists, Ripple uses the failed checks to propose an annex, combined overflow spaces, extra staff or slower economy setup. Bedrock receives the conflicts on a second call when the first succeeded. The planner checks every repair and retains one revision alongside the original options. A feasible repair takes precedence over a failed recommendation. Limiting revision to one round bounds latency and model usage. If every plan fails, Ripple explains the blockers on the closest option.
5. **Commit an approved choice.** Simulation returns the hypothetical state without writing it. Reporting saves a pending analysis while preserving the approved event. Approval requires a stored plan ID and the current revision. The server reconstructs the scenario, verifies the selected plan again, deducts its cost and saves a version with the updated assignments. Concurrent edits force the organiser to refresh.
6. **Collect responses.** Each link retrieves the latest approved assignment for one stakeholder. A reported issue creates a new analysis at that stakeholder's arrangement. This path always uses the local catalogue to prevent unauthenticated model spending. Acceptance and assistance requests stay in the response history.

## The seven mandatory checks

| Check | Rule |
| --- | --- |
| Capacity | The selected space must seat the projected attendance. An already booked annex or marquee cannot add its capacity twice. |
| Budget | The quoted charge must fit the remaining recovery budget, including any reported cut. |
| Time | Setup must fit the planning window. A reported delay extends the window and moves the start date when needed. |
| Resources | Every required piece of equipment and extra crew must be available. Previous staffing commitments carry forward. |
| Vendor availability | No unresolved unavailable team can remain. A cancellation needs an available replacement crew. |
| Accessibility | The organiser must confirm step-free access. |
| Dependencies | The graph must be acyclic. Temporary lighting needs generator power. |

## Assumptions and limits

- An event has one pending report. Quick scenarios are previews. When a pending report exists, typed and structured incidents also open as previews. Publishing one prompts for confirmation before replacing the pending report. Custom scenarios follow the selected arrangement's dependencies. The incident bar parses text into operational changes.
- The time window is a planning input. It does not count down automatically. Cost and risk estimates come from a fixed rate card. Orders, payments, travel safety and access checks still require human confirmation. A resolved node means its revised assignment was approved. Vendor acceptance is tracked separately.
- Restoring a version checks the historical seating as recorded, including temperature, accessibility, table and transport limits. Current check-ins, help requests, available budget and other resource constraints carry forward. A restore is blocked if it would remove a checked-in guest or anyone waiting for help. Restoring assumes no additional fee or setup time. Confirm actual conditions at the venue.
- Custom edges influence reachability. The demo does not infer equipment quantities, travel times or arbitrary scheduling constraints from a graph label.
- Each model response must contain recognised package IDs and short summaries. Missing access, timeouts or malformed responses trigger a labelled local fallback. Generated briefs are advisory. The server computes the actual vendor instructions and all validation outcomes.
- Run `python -m pytest backend/tests/test_engine.py` from the project root with development dependencies installed. The tests use a stub for Bedrock. See [AWS deployment](AWS.md) for live service verification.
