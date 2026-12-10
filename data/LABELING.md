# How the labeled cases were made

The dataset has no labels, so these are our own. They are judgment calls, not ground truth from the people who ran the cluster.

**Status:** first draft, waiting for review.

## Files

- `labels.yaml`: the correct answer for each type of event, with the reason. Edit this one.
- `labeled_cases.jsonl`: real log lines with their correct answers. Generated, so do not edit it.

To regenerate it, download the [Loghub HPC dataset](https://zenodo.org/records/8196385/files/HPC.zip?download=1) and run:

```bash
.venv/bin/python -m scripts.build_labeled_cases --log path/to/HPC.log
```

## Rules

Judge each line alone, using only the v1 runbooks, because the service also sees one line at a time.

| Question | Decision |
|---|---|
| Is it normal, healthy activity? | `routine` |
| Is it a fault, and does a runbook cover exactly this fault? | `action`, with that runbook |
| Anything else, including doubt | `human_review` |

A related topic is not enough for `action`. For example, RB-003 covers a full file system, so a file system panic is `human_review`.

Types marked `doubtful` could reasonably be answered differently. Their reasons say why.

## Three groups

- **tune**: may be used to adjust the prompt or settings.
- **test**: used only for the final score.
- **fresh**: added after the first evaluation. The `harness` method was designed after seeing mistakes in the test group, so a fair comparison also needs event types that nobody had looked at. The `split` method was designed after seeing mistakes in this group too.

All lines of one event type are in the same group. Otherwise the test would contain near copies of lines the service was adjusted on.

## Known limits

- Up to two lines per event type, so rare faults count as much as common ones. The score does not show how often the service is right on live traffic.
- The labels were drafted after seeing the service's answers to 26 lines. They follow the rules above, not those answers.
- The routine patterns in `app/routine.py` come from the same log, so easy routine lines will score close to 100%. Read the score for each decision, not only the total.
