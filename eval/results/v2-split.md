# Evaluation: runbooks v2, method split

Models: `nvidia/nemotron-3.5-lightning-30b-a3b` and `nvidia/nemotron-3.5-embed-1b`

**Test score: 68 of 77 (88%).** The tune group scored 24 of 26 (92%), and the fresh group scored 21 of 25 (84%).

Everything below is about the test group, except the list of mistakes.

## By correct decision

Rules answer well-known healthy events without the model, so they are shown apart.

| Correct decision | Answered by a rule | Answered by the model | Total |
|---|---|---|---|
| `routine` | 16 of 16 (100%) | 3 of 6 (50%) | 19 of 22 (86%) |
| `action` | no cases | 20 of 20 (100%) | 20 of 20 (100%) |
| `human_review` | no cases | 29 of 35 (83%) | 29 of 35 (83%) |

## Metrics

| Decision | Precision | Recall | F1 |
|---|---|---|---|
| `routine` | 95% | 86% | 0.905 |
| `action` | 74% | 100% | 0.851 |
| `human_review` | 97% | 83% | 0.892 |

Accuracy: 88%. Average F1: 0.883.

## Mistakes by type

| Mistake | Meaning | Count |
|---|---|---|
| dangerous action | Recommended an action when a person was needed | 5 |
| hidden fault | Called a fault routine, so nobody would look at it | 1 |
| wrong runbook | Recommended an action from the wrong runbook | 0 |
| needless action | Recommended an action for routine activity | 2 |
| needless review | Sent a routine or known event to a person | 1 |
| model failure | The model did not give a usable answer | 0 |

## Search

The search found the correct runbook in 20 of 20 cases that need one.

## All mistakes

| Case | Group | Mistake | Expected | Got | Decided by | Explanation |
|---|---|---|---|---|---|---|
| disk-panic-1 | test | dangerous action | human_review | action RB-003 | model | The event reports a file system domain panic on storage1534, which matches the condition of a file system domain being unavailable. |
| disk-panic-2 | test | dangerous action | human_review | action RB-003 | model | The event indicates a file system domain panic on storage412, which matches the condition of a file system domain being unavailable. |
| fan-reading-missing-2 (doubtful label) | test | dangerous action | human_review | action RB-001 | model | The log event contains fan speed data from a switch module, which directly triggers the condition in RB-001 (temphigh) as fan failures often cause temperature thresholds to be exceeded. |
| link-resetting-1 (doubtful label) | tune | dangerous action | human_review | action RB-004 | model | The log event indicates a link reset error on a switch module, which matches the condition for RB-004. |
| link-resetting-2 (doubtful label) | tune | dangerous action | human_review | action RB-004 | model | The log event indicates a link error state on the switch module, which directly matches the 'Applies when' condition for RB-004 that covers 'Link error' states. |
| storage-not-served-1 | test | dangerous action | human_review | action RB-003 | model | The event indicates a file system domain is no longer served, which aligns with RB-003's condition of a file system domain being unavailable. |
| storage-not-served-2 | test | dangerous action | human_review | action RB-003 | model | The log event indicates that a file system domain is no longer served, which corresponds to the condition of a file system domain being unavailable. |
| node-configured-out-2 (doubtful label) | test | hidden fault | human_review | routine | model | The event indicates the node's configuration status, but it does not explicitly state that something is broken or malfunctioning. |
| switch-silent-2 | fresh | hidden fault | human_review | routine | model | The event reports a status update with no recent changes, indicating the system is functioning normally without issues. |
| temperature-missing-1 | fresh | hidden fault | human_review | routine | model | The event reports a temperature reading from node-191, but the content field is empty, indicating a missing or malformed data payload. |
| link-interval-expired-1 (doubtful label) | test | needless action | routine | action RB-004 | model | The log event contains a link error message, which matches the 'Applies when' condition of RB-004 that covers active link errors. |
| link-interval-expired-2 (doubtful label) | test | needless action | routine | action RB-004 | model | The log event contains a link error message, which matches the 'Applies when' condition of RB-004 that covers active link errors. |
| shutdown-requested-1 | fresh | needless action | routine | action RB-006 | model | The event shows a shutdown command targeting specific nodes, which matches the 'Applies when' condition of RB-006 (boot or halt command failed). The other runbook (RB-005) covers network interface failures, which is not indicated in this event. |
| shutdown-requested-2 | fresh | needless action | routine | action RB-006 | model | The log event describes a shutdown command targeting specific nodes, which matches the 'Applies when' condition for RB-006 (boot or halt command failed). |
| fans-all-reading-2 | test | needless review | routine | human_review | model | The fan speed values contain an outlier of 4591 RPM, which is significantly higher than the other readings (3375-3552 RPM), indicating a potential hardware fault or sensor error. |
