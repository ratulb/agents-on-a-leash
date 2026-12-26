# Agents on a Leash

A small teaching agent that investigates a Kubernetes deployment with gated, logged actions — and the book that explains it.

- **Book:** [`index.md`](index.md) (GitHub Pages). Read the argument first; the code makes it concrete.
- **Evidence:** [`EVIDENCE.md`](EVIDENCE.md). Real disposable-cluster runs, including failures.

The core idea: do not judge the agent only by the final answer. Judge the path — what it saw, what it proposed, what was blocked, what executed, what was verified, and what was logged.

## What's here

| File | Purpose |
|---|---|
| `index.md` | The book, "Agents on a Leash" (published via GitHub Pages). |
| `agent.py` | The agent loop: event log, model call, one-action-per-turn loop, and the `make_change()` gate. |
| `tools.py` | The tool contract: scoped kubectl reads, one write (`rollout_undo`), name validation, redaction, output trimming, `healthy()`/`verify()`. |
| `test_agent.py` | 9 offline unit tests (fake kubectl + scripted model, no cluster). |
| `run_agent_groq.py` | Runs the agent against a real model via Groq tool-calling (reads `.env`). |
| `run_eval.py` | Runs labeled scenarios on a real cluster and captures evidence (meta/events/db/before-after snapshots). |
| `run_scenarios.sh` | Simple 3-case shell harness (wrong image, bad command, healthy). |
| `setup_venv.sh` / `requirements.txt` | Reproducible Python venv (`openai`, `groq`, `python-dotenv`). |
| `EVIDENCE.md` | Defensible real-run results and caveats. |
| `_config.yml` / `.env.example` | GitHub Pages config / env template (no secrets). |

## How it works

The model proposes tool calls; code executes them. Read tools (`list_pods`, `describe_pod`, `get_logs`, `get_events`) gather evidence. `rollout_undo` is the only write tool and it goes through `make_change()`:

1. target must match the named deployment
2. `healthy()` must be false (coarse precondition)
3. a human approves (recorded); approval expires (TTL) and the revision must be unchanged
4. the action is logged before/after (`executing` -> `executed`); an exception becomes `unknown_effect` and stops the run
5. `verify()` checks rollout + restart stability independently of the model

The model never executes commands and never decides whether its own action worked. See Chapters 4, 5, 7 and 10 in the book.

## Quick start (no cluster, no model)

```bash
python3 -m unittest test_agent.py -v
```

This runs 9 tests covering: fix, rejected, wrong target, healthy-left-alone, changed-during-approval, failed-verification-never-rolls-back-twice, unknown-effect-blocks-later-runs, repeat, redaction-and-bad-name.

## Run on a real (disposable) cluster

> Use a disposable cluster/namespace. The agent can roll back a deployment (gated). Do not point it at production.

### 1. Prereqs

- Linux + `sudo` + `kubectl` access to a cluster.
- Python 3.12+.
- A model endpoint. The built-in runners use Groq (`openai/gpt-oss-120b`); `agent.py` itself can use any OpenAI-compatible endpoint via `LLM_URL`/`LLM_KEY`/`LLM_MODEL`.

The disposable single-node cluster used for the recorded evidence was built with [k8s-easy-install](https://github.com/ratulb/k8s-easy-install) (kubeadm, v1.37.4). Follow that project’s instructions; it expects SSH to localhost and swap off.

### 2. Setup

```bash
bash setup_venv.sh
# or: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

### 3. Configure (no secrets in git)

```bash
cp .env.example .env
# edit .env: set GROQ_API_KEY (or OQ_API_KEY) and GROQ_MODEL
```

`.env` is gitignored. Never commit API keys.

### 4. Run one case (interactive approval)

```bash
kubectl create ns chaos-lab
export AGENT_NAMESPACE=chaos-lab
set -a; source .env; set +a
.venv/bin/python run_agent_groq.py checkout "checkout is crashlooping after a deploy"
```

The agent prints the proposed change and asks for `yes` before mutating.

### 5. Run the evidence harness

`run_eval.py` creates the fault, runs the agent, and captures `meta.json`, `events.json`, `runs.db`, and before/after snapshots. `AGENT_AUTO_APPROVE=1` auto-answers the approval prompt for unattended runs (disclosed); the gate and verifier still run.

```bash
export AGENT_NAMESPACE=chaos-lab AGENT_AUTO_APPROVE=1
set -a; source .env; set +a
kubectl delete ns chaos-lab --ignore-not-found && kubectl create ns chaos-lab
.venv/bin/python run_eval.py --out eval-results --runs 1 \
  --scenarios healthy-false-alarm,wrong-image-unready,wrong-image-tag,bad-start-command
```

`run_scenarios.sh` is a smaller 3-case shell runner that uses the same agent.

## Safety and honesty notes

- Auto-approve is for unattended evaluation on a disposable cluster only. It bypasses the human prompt, not the code gate.
- The agent is intentionally narrow: one namespace, one write tool, one change per run.
- `healthy()` and `verify()` are coarse by design and produced real failures (a blocked-good-rollback and a false-negative on a recovered rollout). See `EVIDENCE.md`.
- Evidence is small-N and model-nondeterministic. Treat it as illustrative, not a benchmark.
- `tools.redact()` catches obvious `key=value`/`bearer` forms only; it is not a secret scanner.

## Publish the book (GitHub Pages)

The book is `index.md` with Jekyll front matter; `_config.yml` configures the theme. Enable GitHub Pages for the repo (deploy from the default branch, `/` root).

## Credits

Book and teaching agent by the [Tech Cottage](https://medium.com/tech-cottage) (ratulb). Disposable-cluster installer used for evidence: [ratulb/k8s-easy-install](https://github.com/ratulb/k8s-easy-install).
