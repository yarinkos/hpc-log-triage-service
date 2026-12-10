# HPC Log Triage Service

An HTTP service that reads one event from a high-performance computing (HPC) cluster log and tells the on-call engineer what to do with it. Every event gets one of three decisions:

| Decision | Meaning |
|---|---|
| `routine` | Normal activity. Nothing to do. |
| `action` | A known fault with a runbook. The response cites the runbook. |
| `human_review` | No runbook clearly applies, or the service is unsure. |

## Definition of Done

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | `POST /triage` returns one of the three decisions with an explanation | Met | `tests/test_triage.py`, `tests/test_http.py` |
| 2 | Every `action` cites a runbook ID and version, enforced in code | Met | `tests/test_triage.py` (missing, made-up and mismatched runbooks) |
| 3 | If the model is unavailable or returns a bad answer, the decision is `human_review` | Met | `tests/test_triage.py`, `tests/test_models.py` |
| 4 | Labeled cases are scored before and after a runbook update, with a release gate | Met | [eval/results/v1-vs-v2.md](eval/results/v1-vs-v2.md), `tests/test_release_gate.py` |
| 5 | Each decision can be traced, and metrics show service health | Open | |
| 6 | The Docker image runs as non-root and takes its configuration at run time | Open | |
| 7 | Kubernetes manifests validate, with probes, limits, graceful shutdown and a NetworkPolicy | Open | |
| 8 | CI runs lint, type checks, tests, image build, manifest validation and security scans | Open | |
| 9 | No secrets in the repository or the image | Open | |
| 10 | The three README questions are answered | Open | |

## How it works

1. **Parse** the line into node, component, state and content.
2. **Filter routine events.** A line that matches a known healthy pattern returns `routine` without calling a model.
3. **Search.** The line is embedded and compared with the runbooks. The two most similar are kept.
4. **Decide.** Nemotron reads the line and those runbooks. There are three methods, described below.
5. **Check.** Code changes the decision to `human_review` if the model cites a runbook that was not retrieved or does not cover the component.

The recommended action is copied from the runbook, not written by the model.

### Decision methods

Set `TRIAGE_METHOD` to choose one. They all go through the same check in step 5.

| Method | What the model answers | Who decides |
|---|---|---|
| `model` | Which of the three decisions is right? | The model |
| `harness` | Is this a fault? Which runbook covers it? Both in one call. | Our code: a fault without a runbook goes to a person |
| `split` (default) | The same two questions in separate calls. The first call does not see the runbooks. | Our code: also, if the two answers disagree, a person decides |

`split` is the default because it did best on the labeled cases. It hid 2 faults, compared with 13 for `model` and 11 for `harness`, at the cost of one more model call per event. This is from a single run of each method, and the results vary slightly between runs. See the [full comparison](eval/results/v1-methods.md).

To see what each method says about one line:

```bash
.venv/bin/python -m scripts.try_methods "2 node-7 node psu 1072762668 1 psu failure"
```

## Assumptions

- The assignment mentions a packet with labeled cases, runbooks and a runbook update. It was not included, and the interviewer confirmed there are no other files. The runbooks here are examples written for this exercise.
- The dataset has no severity labels, so the labeled cases are our own. [data/LABELING.md](data/LABELING.md) explains the rules and their limits.
- The `flag` column in the log is undocumented and is not used.

## Run locally

Requires Python 3.12 and an API key from [build.nvidia.com](https://build.nvidia.com/).

```bash
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
export NVIDIA_API_KEY=...
.venv/bin/uvicorn app.main:production_app --factory --port 8080
```

Send an event:

```bash
curl -s localhost:8080/triage -H 'Content-Type: application/json' \
  -d '{"log_line": "2555797 node-D7 clusterfilesystem fdmn.full 1072762668 1 ServerFileSystem: ServerFileSystem domain storage1241 is full"}'
```

## Evaluate

These commands call the hosted models, so they need the API key.

```bash
.venv/bin/python -m eval.run_eval --runbooks runbooks/v1
.venv/bin/python -m eval.run_eval --runbooks runbooks/v2
.venv/bin/python -m eval.compare_methods --runbooks runbooks/v1
```

The release gate compares the saved results of two runbook versions. It calls no model, and its exit code is 0 to release or 1 to block.

```bash
.venv/bin/python -m eval.release_gate --before v1 --after v2
```

## Would you release the runbook update?

**No.** The test score did not change, but v2 adds a dangerous recommendation.

| | v1 | v2 |
|---|---|---|
| Correct in the test group (77 cases) | 68 | 68 |
| Dangerous actions, all 128 cases | 6 | 7 |
| Recall of `human_review`, test group | 86% | 83% |
| Average F1, test group | 0.881 | 0.883 |

v2 makes two changes ([changelog](runbooks/CHANGELOG.md)):

- **RB-006 got better.** v1 told engineers to retry a shutdown that was cancelled to keep the cluster's quorum. v2 sends it to a person.
- **RB-003 got worse.** It now covers file systems that are full *or unavailable*, so both file system panics get its advice to remove files. A panicked file system may be damaged, and removing files could lose data.

The file system panics decided it. The two changes cancel out in the score, so the score alone would have missed the problem. The average F1 even rose slightly. I would release the RB-006 change by itself and send RB-003 back.

Two notes:

- We wrote this update ourselves, and the RB-003 mistake is deliberate. It tests whether the gate catches a change that reads well but is unsafe.
- The model's answers vary slightly between runs. Two of the five reasons the gate gives, `node-configured-out-2` and `fan-reading-missing-2`, involve runbooks that did not change, so they are probably noise.

## Verify

The tests use a fake model, so they need no API key.

```bash
.venv/bin/pytest
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/mypy app scripts eval
```
