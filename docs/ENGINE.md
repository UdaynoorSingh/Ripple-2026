# How Ripple makes a recovery decision

The sample wedding has 500 guests, a 550-seat lawn, a 350-seat hall, ₹60,000 left for disruptions and 180 minutes to prepare. These values are editable. The venue catalogue, equipment, prices and timings are illustrative and require confirmation before real use.

## Walkthrough

Report heavy rain on the original wedding. The venue becomes critical. NetworkX follows its outgoing edges into seating, catering, decor and transport, then visits their dependent arrangements. Seating is also critical because the hall is too small. Eleven other arrangements need review. A disconnected custom node stays unchanged.

With all demo resources available, the local planner produces these results.

| Strategy | Capacity | Cost | Setup | Decision |
| --- | ---: | ---: | ---: | --- |
| Indoor relocation | 350 | ₹35,000 | 90 min | Blocked, 150 guests lack seats |
| Waterproof tents | 550 | ₹55,000 | 120 min | Eligible with tents and a generator |
| Split venues | 600 | ₹25,000 | 60 min | Eligible with an annex and shuttles |
| Hall B with annex | 550 | ₹48,000 | 105 min | Revised indoor plan, eligible with extra seating and the annex |

Approve **Split venues**. Ripple assigns 250 guests to Hall B and 250 to the pavilion. The organiser has ₹35,000 left. The catering link displays the revised location, a 17:00 setup time and two extra counters. The catering team's response belongs to the new event version.

## Where the decisions happen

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

- An event has one current pending disruption. A new report replaces it. Apply or dismiss one report before planning the next. Custom scenarios follow the selected arrangement's dependencies and offer general coordination options. Free text provides context to the organiser.
- The time window is a planning input. It does not count down automatically. Cost and risk estimates come from a fixed rate card. Orders, payments, travel safety and access checks still require human confirmation. A resolved node means its revised assignment was approved. Vendor acceptance is tracked separately.
- Restoring a version rechecks its layout against the larger of historical and current attendance. The restored snapshot keeps current budget, time window, resource availability, vendor outages and accessibility. Restoring assignments assumes no additional fee or setup time and does not refund recovery spend. Check weather and the actual venue again before restoring.
- Custom edges influence reachability. The demo does not infer equipment quantities, travel times or arbitrary scheduling constraints from a graph label.
- Each model response must contain recognised package IDs and short summaries. Missing access, timeouts or malformed responses trigger a labelled local fallback. Generated briefs are advisory. The server computes the actual vendor instructions and all validation outcomes.
- Run `python -m pytest backend/tests/test_engine.py` from the project root with development dependencies installed. The tests use a stub for Bedrock. See [AWS deployment](AWS.md) for live service verification.
