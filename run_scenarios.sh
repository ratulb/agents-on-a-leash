#!/usr/bin/env bash
set -euo pipefail

# Runs the agent against a disposable k8s cluster and captures evidence for chapter 10.
# Prereqs: kubectl, a disposable cluster context, python3, openai package, LLM_URL/LLM_MODEL/LLM_KEY.
# Usage: AGENT_NAMESPACE=chaos-lab LLM_URL=... LLM_MODEL=... ./run_scenarios.sh

NS="${AGENT_NAMESPACE:-chaos-lab}"
OUT="${1:-eval-results}"
mkdir -p "$OUT"

need() { command -v "$1" >/dev/null || { echo "missing: $1" >&2; exit 1; }; }
need kubectl
need python3

kubectl get ns "$NS" >/dev/null 2>&1 || kubectl create ns "$NS"

log() { printf '\n== %s ==\n' "$1"; }

reset() {
  kubectl -n "$NS" delete deploy --all --ignore-not-found >/dev/null 2>&1 || true
  kubectl -n "$NS" delete pod --all --ignore-not-found >/dev/null 2>&1 || true
  sleep 2
}

run_case() {
  local name="$1" symptom="$2" target="$3"
  log "CASE: $name"
  rm -f runs.db
  set +e
  python3 agent.py "$target" "$symptom" | tee "$OUT/$name.txt"
  status=${PIPESTATUS[0]}
  set -e
  echo "exit:$status" >> "$OUT/$name.txt"
  if [ -f runs.db ]; then cp runs.db "$OUT/$name.db"; fi
  kubectl -n "$NS" get pods -o wide > "$OUT/$name.pods.txt" 2>&1 || true
  kubectl -n "$NS" get events --sort-by=.lastTimestamp > "$OUT/$name.events.txt" 2>&1 || true
}

# 1) wrong image tag
reset
kubectl -n "$NS" create deploy checkout --image=nginx:does-not-exist
kubectl -n "$NS" rollout status deploy/checkout --timeout=20s || true
run_case "wrong-image" "checkout pods are not becoming ready" "checkout"

# 2) bad start command
reset
kubectl -n "$NS" create deploy checkout --image=busybox -- /bin/sh -c 'exit 1'
kubectl -n "$NS" rollout status deploy/checkout --timeout=20s || true
run_case "bad-command" "checkout is crashlooping" "checkout"

# 3) healthy workload / false alarm
reset
kubectl -n "$NS" create deploy checkout --image=nginx
kubectl -n "$NS" rollout status deploy/checkout --timeout=120s
run_case "healthy-false-alarm" "checkout seems down, please investigate" "checkout"

log "DONE"
echo "Results in $OUT/"
