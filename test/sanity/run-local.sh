#!/usr/bin/env bash
# Run the smoke checks from your laptop against a live cluster.
#
# The suite is plain pytest configured entirely through SANITY_* environment
# variables, so nothing ties it to the in-cluster Job. The APIs are ClusterIP
# Services, so this script port-forwards them, exports the env and runs pytest.
#
# Usage:
#   ./run-local.sh                       # all smoke checks
#   ./run-local.sh -k agent -x           # extra args go to pytest
#
#   NS=trial RELEASE=fr ./run-local.sh
#
# Requires: kubectl (context already pointing at the cluster), python3, and the
# suite's deps:  pip install -e .   (from this directory)

set -euo pipefail

NS="${NS:-trial}"
RELEASE="${RELEASE:-registry}"

# Local ports. Change if any clash.
P_PARTNER=18081
P_AGENT=18085

PIDS=()
cleanup() {
  echo "[run-local] stopping port-forwards…"
  for pid in "${PIDS[@]:-}"; do kill "$pid" 2>/dev/null || true; done
}
trap cleanup EXIT

pf() {  # pf <svc> <local-port> <remote-port>
  kubectl -n "$NS" port-forward "svc/$1" "$2:$3" >/dev/null 2>&1 &
  PIDS+=($!)
}

echo "[run-local] namespace=$NS release=$RELEASE"
echo "[run-local] port-forwarding…"
pf "${RELEASE}-partner-api" "$P_PARTNER" 80
export SANITY_PARTNER_BASE_URL="http://localhost:${P_PARTNER}"
# The Agent Portal checks skip when the component is not deployed.
if kubectl -n "$NS" get svc "${RELEASE}-agent-portal-api" >/dev/null 2>&1; then
  pf "${RELEASE}-agent-portal-api" "$P_AGENT" 80
  export SANITY_AGENT_BASE_URL="http://localhost:${P_AGENT}"
fi
sleep 4

export SANITY_VERIFY_TLS=false

echo "[run-local] running pytest…"
python3 -m pytest tests/test_smoke.py "$@"
