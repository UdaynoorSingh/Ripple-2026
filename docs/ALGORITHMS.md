# Three decisions Ripple helps an organiser make

The examples use the 300-guest sample wedding. The [TypeScript implementation](../frontend/lib/operations.ts) reads the current event. The [Python planner](../backend/engine.py) checks the plan again before approval.

## 1. Will dinner push back the end of the wedding?

Open **Timeline** and choose the dinner stage. Switch between **Approved**, **Pending plan** when available, and **Test a delay**. Dinner lasts 90 minutes. The approved schedule leaves a 30-minute gap between dinner and departure.

| Dinner delay | Dinner starts | Departure starts | Event ends | Overrun |
| --- | --- | --- | --- | --- |
| 0 min | 19:00 | 21:00 | 21:45 | 0 min |
| 15 min | 19:15 | 21:00 | 21:45 | 0 min |
| 30 min | 19:30 | 21:00 | 21:45 | 0 min |
| 40 min | 19:40 | 21:10 | 21:55 | 10 min |
| 60 min | 20:00 | 21:30 | 22:15 | 30 min |

All times are IST. Times past midnight include a day offset. The test starts from the approved schedule, so the organiser can compare alternatives without adding the pending delay twice. **Preview recovery** sends the stage ID and delay to the server. **Use this report** saves a proposal. Only approval changes guest passes.

### How the calculation works

1. Store stages by ID in a map, with outgoing links and a count of unmet prerequisites for each stage. Kahn’s topological sort takes ready stages from a queue. If any stages remain unprocessed, Ripple reports a cycle.
2. In the forward pass, use the later of the stage’s requested start and the latest prerequisite finish. Where two paths meet, the longer wait determines the start. The final finish is the maximum end time across all branches.
3. Work backwards from the approved finish. A stage must end by the earliest latest start of any successor. Subtracting its duration gives its own latest start. The difference from its approved start is **total float**, the delay it can absorb without moving the finish. **Free float** measures the gap before a direct successor has to move.

The scheduler takes O(V + E) time and space for V stages and E dependencies. It assumes fixed durations and finish-to-start links. It does not estimate travel times or optimise shared staffing.

## 2. Which arrangements depend on the venue?

Open **Ripple graph** and select **Trace impact**. Choose the venue and food counters. The sample path goes through catering, a total of two links. Reverse the direction to inspect prerequisites.

Ripple builds an adjacency list and traverses it with breadth-first search. It records the first parent and distance for each visited arrangement. This produces a shortest path by number of links. The count includes each reachable arrangement once. A connection shows possible exposure, so the organiser still needs to check the actual impact.

Traversal takes O(V + E) time and space. Reconstructing a path of length L takes O(L) time. A start with no reachable destinations produces an empty state.

## 3. Which pass belongs to this guest?

Open the search icon or press **Ctrl+K** or **⌘K**. Enter **mee iy** or **G003** and press Enter. Arrow keys move between matches. Results show IDs and table numbers to distinguish guests with the same name.

A trie indexes normalised Unicode tokens in guest names and IDs. Each prefix stores a set of matching records. The search examines the smallest matching set and checks membership in the others. Building the index takes O(C) expected time and space for C indexed characters. A query costs O(Q + K × M) on average for Q query characters, K tokens and M records in the smallest set, before rendering.

## Reproduce the checks

Run from the repository root after installing the development dependencies in the [setup guide](../README.md).

```powershell
npm.cmd --prefix frontend test
.venv\Scripts\python.exe -m pytest -q backend/tests
```

The [frontend tests](../frontend/operations.test.mjs) exercise each delay from 0 through 180 minutes on all six sample stages. They also cover converging paths, independent branches, invalid schedules, reverse traversal, duplicate names and Unicode. The [API tests](../backend/tests/test_api.py) check preview isolation, approval, invalid stage requests and repeated delays across midnight.
