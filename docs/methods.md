# The three decision methods

All three send events that are not routine to Nemotron, and all three go through the same guardrail afterwards. They differ in what the model is asked, and in who makes the decision.

| | 1. `model` | 2. `harness` | 3. `split` (chosen) |
|---|---|---|---|
| **What Nemotron is asked** | Which decision is right? | Is it a fault? Which runbook? | The same two questions |
| **Calls to the model** | One | One, with both questions | **Two, one per question** |
| **Does the model see the runbooks when it decides whether it is a fault?** | Yes | Yes | **No** |
| **Who decides** | The model | Our code | Our code |
| **Faults hidden as routine** (of 102) | 13 | 11 | **2** |
| **Correct in the test group** (of 77) | 61 | 61 | **68** |

## Why the third

In the first two, the model saw the runbooks while it judged the event, and it confused "no runbook matches" with "nothing is wrong". Asked "is this a fault?" without seeing any runbook, it rarely made that mistake.

The cost is one more model call for each event that reaches the model.

The numbers come from one run of each method. `split` was designed after seeing mistakes in these cases, so its lead on new events may be smaller. See the [full comparison](../eval/results/v1-methods.md), and the code in [app/methods.py](../app/methods.py).
