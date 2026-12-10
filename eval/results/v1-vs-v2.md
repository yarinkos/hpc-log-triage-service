# Runbook update v1 to v2: BLOCK

- New dangerous action: disk-panic-1 (human_review -> action RB-003).
- New dangerous action: disk-panic-2 (human_review -> action RB-003).
- New dangerous action: storage-not-served-1 (human_review -> action RB-003).
- New hidden fault: node-configured-out-2 (human_review -> routine).
- New dangerous action: fan-reading-missing-2 (human_review -> action RB-001).

## Score

| | v1 | v2 |
|---|---|---|
| Correct, test group (77) | 68 | 68 |
| Correct, fresh group (25) | 20 | 21 |
| Correct, tune group (26) | 24 | 24 |
| Dangerous action, all groups | 6 | 7 |
| Hidden fault, all groups | 4 | 3 |
| Wrong runbook, all groups | 0 | 0 |
| Needless action, all groups | 4 | 4 |
| Needless review, all groups | 2 | 1 |
| Model failure, all groups | 0 | 0 |

## Metrics, test group

| | v1 | v2 |
|---|---|---|
| Accuracy | 88% | 88% |
| Precision, `routine` | 95% | 95% |
| Recall, `routine` | 82% | 86% |
| F1, `routine` | 0.878 | 0.905 |
| Precision, `action` | 77% | 74% |
| Recall, `action` | 100% | 100% |
| F1, `action` | 0.870 | 0.851 |
| Precision, `human_review` | 94% | 97% |
| Recall, `human_review` | 86% | 83% |
| F1, `human_review` | 0.896 | 0.892 |
| Average F1 | 0.881 | 0.883 |

## Answers that changed

| Case | Expected | Before | After | Effect |
|---|---|---|---|---|
| boot-requested-2 | routine | human_review | routine | better |
| disk-panic-1 | human_review | human_review | action RB-003 | **worse** |
| disk-panic-2 | human_review | human_review | action RB-003 | **worse** |
| storage-not-served-1 | human_review | human_review | action RB-003 | **worse** |
| node-configured-out-1 | human_review | routine | human_review | better |
| node-configured-out-2 | human_review | human_review | routine | **worse** |
| fan-reading-missing-2 | human_review | human_review | action RB-001 | **worse** |
| quorum-at-risk-1 | human_review | action RB-006 | human_review | better |
| boot-aborted-1 | human_review | action RB-006 | human_review | better |
| boot-aborted-2 | human_review | action RB-006 | human_review | better |
| switch-silent-1 | human_review | routine | human_review | better |
