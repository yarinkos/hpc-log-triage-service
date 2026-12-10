# Evaluation: runbooks v1, method split

Models: `nvidia/nemotron-3.5-lightning-30b-a3b` and `nvidia/nemotron-3.5-embed-1b`

**Test score: 68 of 77 (88%).** The tune group scored 24 of 26 (92%), and the fresh group scored 20 of 25 (80%).

Everything below is about the test group, except the list of mistakes.

## By correct decision

Rules answer well-known healthy events without the model, so they are shown apart.

| Correct decision | Answered by a rule | Answered by the model | Total |
|---|---|---|---|
| `routine` | 16 of 16 (100%) | 2 of 6 (33%) | 18 of 22 (82%) |
| `action` | no cases | 20 of 20 (100%) | 20 of 20 (100%) |
| `human_review` | no cases | 30 of 35 (86%) | 30 of 35 (86%) |

## Metrics

| Decision | Precision | Recall | F1 |
|---|---|---|---|
| `routine` | 95% | 82% | 0.878 |
| `action` | 77% | 100% | 0.870 |
| `human_review` | 94% | 86% | 0.896 |

Accuracy: 88%. Average F1: 0.881.

## Mistakes by type

| Mistake | Meaning | Count |
|---|---|---|
| dangerous action | Recommended an action when a person was needed | 4 |
| hidden fault | Called a fault routine, so nobody would look at it | 1 |
| wrong runbook | Recommended an action from the wrong runbook | 0 |
| needless action | Recommended an action for routine activity | 2 |
| needless review | Sent a routine or known event to a person | 2 |
| model failure | The model did not give a usable answer | 0 |

## Search

The search found the correct runbook in 20 of 20 cases that need one.

## All mistakes

| Case | Group | Mistake | Expected | Got | Decided by | Explanation |
|---|---|---|---|---|---|---|
| boot-aborted-1 (doubtful label) | test | dangerous action | human_review | action RB-006 | model | The event shows a boot command was aborted, which matches RB-006's condition of a boot command ending in an error or timeout. RB-002 requires a reported PSU failure, which is not present. |
| boot-aborted-2 (doubtful label) | test | dangerous action | human_review | action RB-006 | model | The log event shows a boot command on node 3991 that was aborted, which directly matches RB-006's condition of a boot command ending in an error or timeout. |
| link-resetting-1 (doubtful label) | tune | dangerous action | human_review | action RB-004 | model | The log event indicates a link reset error on the interconnect switch module, which directly matches the condition "Link error" in RB-004's Applies when section. |
| link-resetting-2 (doubtful label) | tune | dangerous action | human_review | action RB-004 | model | The log event contains the state "Link in reset" and component "switch_module", which aligns with RB-004's "Applies when" condition for an active link error. The event does not indicate temperature issues, so RB-001 does not apply. |
| quorum-at-risk-1 | test | dangerous action | human_review | action RB-006 | model | The log event indicates a shutdown command error on node 2112, which directly matches RB-006's condition of a failed boot or halt command. |
| storage-not-served-2 | test | dangerous action | human_review | action RB-003 | model | The log event indicates a cluster file system domain is no longer served, which is a storage infrastructure issue. RB-003 applies because its 'Applies when' condition matches the 'fdmn.full' scenario related to a file system domain problem. RB-006 is for boot/halt command failures and does not apply. |
| node-configured-out-1 (doubtful label) | test | hidden fault | human_review | routine | model | The event indicates the node's configuration status, but it does not explicitly state that something is broken or malfunctioning. |
| switch-silent-1 | fresh | hidden fault | human_review | routine | model | The event reports a status update indicating 'no recent update', which suggests a lack of recent activity or communication, but does not explicitly state that something is broken or malfunctioning. |
| switch-silent-2 | fresh | hidden fault | human_review | routine | model | The event reports a status update with no recent changes, which does not indicate a failure or malfunction. |
| temperature-missing-1 | fresh | hidden fault | human_review | routine | model | The event reports a temperature reading from node-191, but the content field is empty, indicating a data anomaly or missing information. |
| link-interval-expired-1 (doubtful label) | test | needless action | routine | action RB-004 | model | The log event contains a link error message, which matches the 'Applies when' condition of RB-004 that covers switch module link errors. |
| link-interval-expired-2 (doubtful label) | test | needless action | routine | action RB-004 | model | The log event contains a link error message, which matches the 'Applies when' condition of RB-004. |
| shutdown-requested-1 | fresh | needless action | routine | action RB-006 | model | The log event shows a shutdown command targeting specific nodes, which matches the 'Applies when' condition of RB-006 (boot or halt command failed). |
| shutdown-requested-2 | fresh | needless action | routine | action RB-006 | model | The log event contains a shutdown command targeting specific nodes, which matches the 'Applies when' condition for RB-006 (boot or halt command failed). |
| boot-requested-2 | test | needless review | routine | human_review | model | The two checks disagree. The event does not look like a fault, but RB-006 may apply: The log event describes a boot command targeting specific nodes, which matches the 'Applies when' condition for RB-006 (boot or halt command failed). |
| fans-all-reading-2 | test | needless review | routine | human_review | model | The fan speed values contain an outlier of 4591, which is significantly higher than the other readings and likely indicates a hardware fault or sensor error. |
