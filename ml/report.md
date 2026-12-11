# Will a fault resolve by itself?

Made by `python -m ml.resolution_model`. The model predicts whether a fault that needs a person will resolve by itself within 30 minutes.

It was trained on the oldest 59,596 faults in the log, and tested on the newest 17,043. Of the test faults, 37% resolved by themselves.

## How well it tells the two apart

The score is ROC AUC: 0.5 is guessing, and 1 is perfect.

| Faults | Simple rule | Logistic regression | Neural head |
|---|---|---|---|
| **All** (17,043) | 0.74 | 0.88 | 0.87 |
| `node status not responding` (2,090) | 0.50 | 0.07 | 0.62 |
| `node status configured out` (2,442) | 0.50 | 0.85 | 0.77 |
| `gige temperature warning` (10,436) | 0.50 | 0.79 | 0.80 |
| `gige temperature critical` (1,500) | 0.50 | 0.76 | 0.76 |
| `partition status blocked` (473) | 0.50 | 0.55 | 0.69 |
| `tserver status not-responding` (102) | 0.50 | 0.39 | 0.58 |

## What it means for the review queue

| The neural head says | Faults | How often it was right |
|---|---|---|
| Very unlikely to resolve (10% or less): look first | 31% (5,364) | 97% |
| Very likely to resolve (90% or more): look last | 5% (788) | 94% |
