# Method comparison

Runbooks v1, runs per method: model 1, harness 1, split 1. Numbers are averages per run, with the range in parentheses if the runs differed.

## Test group: 77 cases

(harness and split were designed after seeing mistakes here)

| | `model` | `harness` | `split` |
|---|---|---|---|
| **Correct** | 61 | 61 | 68 |
| dangerous action | 4 | 5 | 4 |
| hidden fault | 9 | 7 | 0 |
| wrong runbook | 0 | 0 | 0 |
| needless action | 2 | 3 | 2 |
| needless review | 1 | 1 | 3 |
| model failure | 0 | 0 | 0 |

## Fresh group: 25 cases

(added before harness was built, but split was designed after seeing mistakes here)

| | `model` | `harness` | `split` |
|---|---|---|---|
| **Correct** | 20 | 20 | 21 |
| dangerous action | 0 | 0 | 0 |
| hidden fault | 4 | 4 | 2 |
| wrong runbook | 0 | 0 | 0 |
| needless action | 1 | 1 | 2 |
| needless review | 0 | 0 | 0 |
| model failure | 0 | 0 | 0 |

## Cases where the methods differ

| Case | Expected | `model` | `harness` | `split` |
|---|---|---|---|---|
| fans-all-reading-2, test | routine | human_review x1 | routine x1 | human_review x1 |
| boot-requested-1, test | routine | routine x1 | action RB-006 x1 | human_review x1 |
| boot-requested-2, test | routine | routine x1 | human_review x1 | human_review x1 |
| storage-no-server-1, tune | human_review | human_review x1 | routine x1 | human_review x1 |
| storage-no-server-2, tune | human_review | human_review x1 | routine x1 | human_review x1 |
| storage-not-served-1, test | human_review | action RB-003 x1 | action RB-003 x1 | human_review x1 |
| storage-not-served-2, test | human_review | human_review x1 | action RB-003 x1 | human_review x1 |
| gige-fan-failed-1, test | human_review | routine x1 | human_review x1 | human_review x1 |
| gige-fan-failed-2, test | human_review | routine x1 | human_review x1 | human_review x1 |
| node-fan-failed-1, test | human_review | routine x1 | human_review x1 | human_review x1 |
| node-configured-out-1 (doubtful label), test | human_review | routine x1 | routine x1 | human_review x1 |
| node-configured-out-2 (doubtful label), test | human_review | routine x1 | routine x1 | human_review x1 |
| partition-blocked-1 (doubtful label), test | human_review | human_review x1 | routine x1 | human_review x1 |
| partition-blocked-2 (doubtful label), test | human_review | human_review x1 | routine x1 | human_review x1 |
| nodesets-inconsistent-1, test | human_review | routine x1 | routine x1 | human_review x1 |
| nodesets-inconsistent-2, test | human_review | routine x1 | human_review x1 | human_review x1 |
| fan-reading-missing-2 (doubtful label), test | human_review | human_review x1 | routine x1 | human_review x1 |
| member-add-failed-2, test | human_review | routine x1 | human_review x1 | human_review x1 |
| shutdown-requested-2, fresh | routine | routine x1 | routine x1 | action RB-006 x1 |
| node-unknown-1, fresh | human_review | routine x1 | routine x1 | human_review x1 |
| node-unknown-2, fresh | human_review | human_review x1 | routine x1 | human_review x1 |
| switch-silent-1, fresh | human_review | routine x1 | routine x1 | human_review x1 |
| install-failed-1, fresh | human_review | routine x1 | human_review x1 | human_review x1 |
| temperature-missing-1, fresh | human_review | human_review x1 | human_review x1 | routine x1 |
