# HPC Log Triage Service

An HTTP service that reads one event from a high-performance computing (HPC) cluster log and tells the on-call engineer what to do with it. Every event gets one of three decisions:

| Decision | Meaning |
|---|---|
| `routine` | Normal activity. Nothing to do. |
| `action` | A known fault with a runbook. The response cites the runbook. |
| `human_review` | No runbook clearly applies, or the service is unsure. |

## Also in this repository

- **[A model that sorts the human review queue](#experiment-will-a-fault-resolve-by-itself).** A small PyTorch model predicts which faults will resolve by themselves within 30 minutes. Its labels come from the log itself, with no manual labeling. It marked 31% of the faults "look first", and 97% of those did not resolve by themselves.
- **[Three decision methods, compared](docs/methods.md).** The default hides 2 faults, compared with 13 and 11 for the other two.
- **[A release gate for runbook updates](#would-you-release-the-runbook-update).** It blocks the v2 runbooks in [pull request #4](https://github.com/yarinkos/hpc-log-triage-service/pull/4), even though the score did not fall.
- **[Load control](#limiting-model-calls) and [autoscaling](#optional-autoscaling).** A decision cache, a limit on model calls, and KEDA scaling on busy model slots.
- **[An optional AWS queue for human reviews](#optional-a-queue-for-human-reviews),** created by ACK and reached with Pod Identity.

## Definition of Done

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | `POST /triage` returns one of the three decisions with an explanation | Met | `tests/test_triage.py`, `tests/test_http.py` |
| 2 | Every `action` cites a runbook ID and version, enforced in code | Met | `tests/test_triage.py` (missing, made-up and mismatched runbooks) |
| 3 | If the model is unavailable or returns a bad answer, the decision is `human_review` | Met | `tests/test_triage.py`, `tests/test_models.py` |
| 4 | Labeled cases are scored before and after a runbook update, with a release gate | Met | [eval/results/v1-vs-v2.md](eval/results/v1-vs-v2.md), `tests/test_release_gate.py` |
| 5 | Each decision can be traced, and metrics show service health | Met | `tests/test_logs.py`, `tests/test_http.py` |
| 6 | The Docker image runs as non-root and takes its configuration at run time | Met | [Run in Docker](#run-in-docker), `tests/test_config.py` |
| 7 | Kubernetes manifests validate, with probes, limits, graceful shutdown and a NetworkPolicy | Met | [deploy/k8s](deploy/k8s), and the "Kubernetes manifests" job in CI |
| 8 | CI runs lint, type checks, tests, image build, manifest validation and security scans | Met | [CI runs](https://github.com/yarinkos/hpc-log-triage-service/actions/workflows/ci.yml) |
| 9 | No secrets in the repository or the image | Met | gitleaks and Trivy in CI |
| 10 | The main design and operations questions are answered | Met | [Design choice](#which-design-choice-mattered-most-and-what-was-the-trade-off), [runbook update](#would-you-release-the-runbook-update), [worse advice](#the-api-is-healthy-but-operators-report-worse-advice-what-first) |

## How it works

1. **Parse** the line into node, component, state and content.
2. **Filter routine events.** A line that matches a known healthy pattern returns `routine` without calling a model.
3. **Search.** The line is embedded and compared with the runbooks. The two most similar are kept.
4. **Decide.** Nemotron reads the line and those runbooks. There are three methods, described below.
5. **Check.** Code changes the decision to `human_review` if the model cites a runbook that was not retrieved or does not cover the component.

The recommended action is copied from the runbook, not written by the model.

### Limiting model calls

The model is the only expensive step, so only events that need it are limited:

- **Cache:** if the model already decided about an identical event in the last 5 minutes, the service reuses that decision. Identical means the same component, state and content, so the same fault on 100 nodes needs one model call. The response says `"cached": true`. A failed model call is not remembered.
- **Limit:** at most 8 events use the model at the same time in each pod. Any more get HTTP 429 with `Retry-After: 1`, so the sender can try again. Routine events, health checks and metrics are never refused.

In a test with the limit set to 2, five faults sent at once got two answers and three 429 responses. The same fault then arrived from three nodes: the first took 0.9 seconds, and the other two came from the cache in 2 milliseconds.

### Decision methods

Set `TRIAGE_METHOD` to choose one. They all go through the same check in step 5.

| Method | What the model answers | Who decides |
|---|---|---|
| `model` | Which of the three decisions is right? | The model |
| `harness` | Is this a fault? Which runbook covers it? Both in one call. | Our code: a fault without a runbook goes to a person |
| `split` (default) | The same two questions in separate calls. The first call does not see the runbooks. | Our code: also, if the two answers disagree, a person decides |

`split` is the default because it did best on the labeled cases. It hid 2 faults, compared with 13 for `model` and 11 for `harness`, at the cost of one more model call per event. This is from a single run of each method, and the results vary slightly between runs. See [the three methods side by side](docs/methods.md), and the [full comparison](eval/results/v1-methods.md).

To see what each method says about one line:

```bash
.venv/bin/python -m scripts.try_methods "2 node-7 node psu 1072762668 1 psu failure"
```

## Which design choice mattered most, and what was the trade-off?

**The model answers questions, and our code makes the decision.** The model is asked two separate questions: is this a fault, and which runbook covers it? If it sees a fault but no matching runbook, our code always sends the event to a person.

At first the model chose the decision itself. It often confused "no runbook matches" with "nothing is wrong", and called real faults `routine`, so nobody would have looked at them. Asking both questions in one call barely helped. Asking about the fault first, without showing the runbooks, fixed most of it:

| Out of 102 test and fresh cases | `model` | `harness` | `split` |
|---|---|---|---|
| Correct | 81 | 81 | 89 |
| Faults hidden as `routine` | 13 | 11 | 2 |
| Events sent to a person for no reason | 1 | 1 | 3 |

What we gave up:

- **More calls.** Each event that reaches the model needs two chat calls instead of one, so the service reaches the NVIDIA request limit sooner. Twelve requests at once were enough to have some refused, and those events went to a person.
- **A little more work for engineers,** because more events go to a person for no reason. A hidden fault costs more than an extra look.

These numbers come from one run of each method, and `split` was designed after seeing mistakes in these cases, so its lead on new events may be smaller.

## Assumptions

- The dataset comes without runbooks, so the runbooks and the runbook update here are examples written for this project.
- The dataset has no severity labels, so the labeled cases are our own. [data/LABELING.md](data/LABELING.md) explains the rules and their limits.
- The `flag` column in the log is undocumented and is not used.

## Run locally

Requires Python 3.12 and an API key from [build.nvidia.com](https://build.nvidia.com/).

```bash
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
export NVIDIA_API_KEY=...
.venv/bin/python -m app
```

Send an event:

```bash
curl -s localhost:8080/triage -H 'Content-Type: application/json' \
  -d '{"log_line": "2555797 node-D7 clusterfilesystem fdmn.full 1072762668 1 ServerFileSystem: ServerFileSystem domain storage1241 is full"}'
```

## Logs and metrics

**Logs explain one decision.** Every decision is one JSON line on standard output. Use the `trace_id` from the response to find it:

```json
{"level": "INFO", "message": "triage_decision", "trace_id": "6df0e61d...", "log_line": "125111 node-D7 clusterfilesystem fdmn.panic ...", "decision": "human_review", "source": "model", "retrieved": {"RB-003": 0.383, "RB-006": 0.179}, "model_answers": {"is_fault": "yes", "runbook_id": null}, "error": null, "duration_ms": 2332, "method": "split", "runbook_set": "v1"}
```

This example is shortened. `model_answers` is what the model said, and `decision` is what the service did with it.

**Metrics show the whole service.** `GET /metrics` returns them in Prometheus format:

| Metric | What it shows |
|---|---|
| `triage_decisions_total` | How many decisions of each kind, and whether a rule, the model, the guardrail or the fallback made them |
| `triage_duration_seconds` | How long each event takes |
| `model_call_duration_seconds` | How long the NVIDIA API takes |
| `model_call_failures_total` | Failed calls to the NVIDIA API, including `RateLimitError` |
| `triage_rejected_total` | Events refused with HTTP 429 because the model was busy |
| `decision_cache_lookups_total` | Events that needed the model, and whether a recent decision was reused |
| `model_slots_busy`, `model_slots_total` | Events using the model now, and how many may. Autoscaling uses these. |
| `review_queue_messages_total` | Events sent to the human review queue, if it is on |
| `triage_info` | Which models, method and runbooks are running |

**Health checks:** `GET /healthz` says whether the process is alive. `GET /readyz` says whether it is configured.

## The API is healthy, but operators report worse advice. What first?

**First, check what changed.** A health check shows that the service answers, not that its answers are good. The advice depends on the model, the method and the runbooks, and `triage_info` shows which ones are running. Compare it with the last time the advice was good. A runbook update is the likeliest cause, because it changes most often and can go wrong without any error.

Then:

1. **Find the bad decisions by `trace_id`.** The log shows whether the search found the wrong runbook, the model misjudged the event, or the model failed and the service fell back.
2. **Compare the mix of decisions** in `triage_decisions_total` with last week. More `routine` could mean hidden faults.
3. **Run the evaluation again.** If nothing changed on our side but the score fell, the hosted model itself may have changed. If the score held, the cluster may be producing new kinds of events, so add the reported cases to the labeled data.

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

## Run in Docker

```bash
docker build -t hpc-log-triage .
docker run --rm -p 8080:8080 -e NVIDIA_API_KEY \
  --read-only --cap-drop ALL --security-opt no-new-privileges hpc-log-triage
```

`-e NVIDIA_API_KEY` passes the key from your shell, so it is never written into the image. The last line of options is not required. It shows that the service needs no special permissions.

- **Non-root:** the container runs as user 10001 and cannot change its own code.
- **Repeatable:** the base image is pinned by digest, and every dependency by version and hash in `requirements.lock`.
- **Graceful shutdown:** on SIGTERM, the service stops taking requests and gives open ones up to 30 seconds to finish.
- **Only released runbooks:** the image contains v1. It leaves out v2, which the release gate blocked.

Set options with `-e`:

| Variable | Default | Meaning |
|---|---|---|
| `NVIDIA_API_KEY` | none | Key for build.nvidia.com. Without it, every event that is not routine goes to a person. |
| `PORT` | `8080` | Port to listen on |
| `TRIAGE_METHOD` | `split` | `model`, `harness` or `split` |
| `RUNBOOK_DIR` | `runbooks/v1` | Folder with the runbooks |
| `CHAT_MODEL` | `nvidia/nemotron-3.5-lightning-30b-a3b` | Model that analyzes events |
| `MODEL_TIMEOUT_S` | `15` | Time limit for one call to the NVIDIA API |
| `SHUTDOWN_TIMEOUT_S` | `30` | Time that open requests get to finish |
| `MAX_MODEL_EVENTS` | `8` | Events that may use the model at the same time, in each pod |
| `DECISION_CACHE_S` | `300` | How long to reuse a decision. `0` turns the cache off. |
| `HUMAN_REVIEW_QUEUE_URL` | none | Optional [queue for human reviews](#optional-a-queue-for-human-reviews) |

After changing a dependency in `pyproject.toml`, update the lock file:

```bash
.venv/bin/uv pip compile pyproject.toml --universal --python-version 3.12 --generate-hashes -o requirements.lock
```

## Run in Kubernetes

The files are in [deploy/k8s](deploy/k8s). They expect the image at `ghcr.io/yarinkos/hpc-log-triage-service:0.1.0`, which is not published yet.

```bash
kubectl apply -f deploy/k8s/namespace.yaml
kubectl -n hpc-triage create secret generic nvidia-api --from-literal=NVIDIA_API_KEY="$NVIDIA_API_KEY"
kubectl apply -k deploy/k8s
```

- **Health probes:** a startup and a liveness probe call `/healthz`, and a readiness probe calls `/readyz`.
- **Graceful shutdown:** a pod keeps serving for 5 seconds while traffic moves away, then gets 30 seconds to finish open requests.
- **No downtime:** an update starts a new pod before it stops an old one, and when Kubernetes drains a node, a disruption budget lets it stop only one pod at a time.
- **Least privilege:** pods run as non-root with a read-only file system, no Linux capabilities and no Kubernetes credentials.
- **Network:** only namespaces labeled `hpc-triage-client=true` can call the service. The service itself can only look up names and make HTTPS calls to public addresses. A standard NetworkPolicy cannot limit it to the NVIDIA host by name.

## Optional: autoscaling

[deploy/keda](deploy/keda) adds pods when the model slots are busy, using KEDA and Prometheus. It keeps between 2 and 6 pods, and aims for 70% of each pod's 8 slots in use.

CPU would be the wrong signal. The pods spend most of their time waiting for the NVIDIA API, and used about 16% of a CPU under load, so they can be full while the CPU looks idle. The upper limit matters too: every pod adds 8 more calls to the NVIDIA API, so pods times `MAX_MODEL_EVENTS` must stay within the quota.

```bash
kubectl apply -k deploy/keda
```

It needs KEDA and Prometheus in the cluster, so CI validates the files but nothing here has run them.

## Optional: a queue for human reviews

By default, `human_review` is only an answer. If nobody reads it, it is lost. With this option, the service also sends each of these events to an Amazon SQS queue, where engineers can work through them.

It is off unless `HUMAN_REVIEW_QUEUE_URL` is set. If sending fails, the caller still gets the answer, and the failure shows up in the logs and in `review_queue_messages_total`.

[deploy/aws](deploy/aws) sets it up on EKS:

- **ACK** (AWS Controllers for Kubernetes) creates the queue from [queue.yaml](deploy/aws/queue.yaml), so developers need no AWS permissions of their own.
- **EKS Pod Identity** lets the pods send to the queue with no stored AWS keys. They can send to this queue and do nothing else.
- **The network policy** gets one exception, for the address that Pod Identity uses.

To use it, replace the example account, region and cluster name in `deploy/aws`, and run:

```bash
kubectl apply -k deploy/aws
```

CI validates these files, and the tests check the code against a fake queue. None of it has run on a real AWS account.

## Experiment: will a fault resolve by itself?

Many events sent to a person fix themselves within minutes. [ml/resolution_model.py](ml/resolution_model.py) trains a small PyTorch model to predict which ones, so that engineers can look at the others first. The service does not use it yet.

- **No labeling needed.** The log shows how each fault ended. "Not responding" followed by "running" resolved, and followed by "configured out" did not. That gives about 85,000 examples.
- **The model** is a small neural head on top of a frozen Nemotron embedding and the recent history of the node.
- **It is tested on the newest 20% of the log,** after training on the oldest 70%, so it never sees the future.

The [results](ml/report.md) are scored by how well each approach tells the two kinds apart, where 0.5 is guessing and 1 is perfect:

| Simple rule | Logistic regression | Neural head |
|---|---|---|
| 0.74 | 0.88 | 0.87 |

It put 31% of the faults in "look first", and 97% of those did not resolve by themselves. The neural head did not beat logistic regression overall. What helps is the node's history, more than the type of model.

It must only sort the queue and never remove events from it. Some faults may have resolved because somebody fixed them, and the log does not say which.

To train it, download the [Loghub HPC dataset](https://zenodo.org/records/8196385/files/HPC.zip?download=1) and run:

```bash
.venv/bin/pip install -e ".[dev,ml]"
.venv/bin/python -m ml.resolution_model --log path/to/HPC.log
```

## CI and releases

Three workflows in [.github/workflows](.github/workflows):

| Workflow | When it runs | What it does |
|---|---|---|
| `ci.yml` | Every pull request, and every push to `main` | The checks below |
| `release.yml` | After a merge to `main` that changes the service | Picks the next version from the commit messages, tags it, creates a GitHub release, and publishes the image to `ghcr.io` |
| `evaluate.yml` | By hand | Runs the labeled cases through the real model. Needs an `NVIDIA_API_KEY` repository secret. |

CI does not call the model, so it needs no API key. It checks:

| What | Tool |
|---|---|
| Lint, types, unit and HTTP tests | ruff, mypy, pytest |
| **Secrets** in the code and its whole history | gitleaks |
| **Secrets** in the image | Trivy |
| **Image vulnerabilities**, high or critical, that have a fix | Trivy. The full report is in the run summary and in the Security tab. |
| **Image size**, at most 100 MB compressed | `docker image inspect` |
| The image runs as non-root and shuts down cleanly | Docker |
| Insecure code and vulnerable dependencies | bandit, pip-audit |
| Kubernetes manifests | kubeconform, Trivy |
| The runbooks set in Kubernetes passed the release gate | `eval.release_gate` |

To run the basic checks before each commit:

```bash
.venv/bin/pre-commit install
```

Releases use [python-semantic-release](https://python-semantic-release.readthedocs.io/) and [Conventional Commits](https://www.conventionalcommits.org/). After a merge, it reads the commit messages since the last release:

| Commit message | Release |
|---|---|
| `fix: handle empty log lines` | Patch: 0.1.0 to 0.1.1 |
| `feat: add a decision cache` | Minor: 0.1.0 to 0.2.0 |
| `feat!: change the response format` | Major, from version 1.0.0 on. Before that, minor. |
| `docs:`, `test:`, `ci:`, `refactor:` | None |

The version exists only as a git tag. Nothing is committed back to `main`, which is protected. Changes to the README or the tests alone do not start the workflow. The first release was made by running the workflow by hand with `force` set to `minor`.

## Known limitations and next steps

- **A queue for incoming events.** The service answers each request right away, because a person may be waiting for the answer. If events arrive as a stream, for example from Kafka, a queue in front of the service would suit better.
- **Shadow mode for new runbooks.** The release gate tests a runbook update on 128 labeled cases. Next, a new version could also run on live traffic next to the current one, with only the current answers going to engineers, and the two compared.
- **Connect the resolution model to the review queue.** The model predicts which faults will resolve by themselves, but nothing uses it yet. It could sort events into an urgent queue and a can-wait queue.
- **The release gate does not notice prompt or model changes.** It knows when the runbooks or the labeled cases change since the last evaluation, but not when the prompt or the model does.
- **AWS and KEDA have not run on a real cluster.** CI validates their files, and the code is tested against a fake queue.

## Verify

The tests use a fake model, so they need no API key.

```bash
.venv/bin/pytest
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/mypy app scripts eval
```
