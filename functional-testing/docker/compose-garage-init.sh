#!/usr/bin/env bash
# Provision Garage for the functional gate the same way commons does for the
# openg2p/garage Helm chart (v2.2): layout assign/apply, import fixed keys,
# create buckets, grant ACLs. Image is distroless — run via compose exec.
#
# Usage (from repo root or this directory):
#   ./functional-testing/docker/compose-garage-init.sh
#   FUNC_COMPOSE_PROJECT=myproj ./functional-testing/docker/compose-garage-init.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
COMPOSE_FILE="${ROOT}/functional-testing/docker/docker-compose.gate.yaml"
PROJECT_NAME="${FUNC_COMPOSE_PROJECT:-func-gate-rp}"
COMPOSE=(docker compose -p "${PROJECT_NAME}" -f "${COMPOSE_FILE}")

# Must match x-s3-access-key / x-s3-secret-key in docker-compose.gate.yaml
# Garage v2.2: Key ID = GK + 12 hex bytes (24 hex chars); secret = 32 bytes hex.
KEY_ID="${GARAGE_ACCESS_KEY:-GK0123456789abcdef01234567}"
KEY_SECRET="${GARAGE_SECRET_KEY:-0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef}"
BUCKETS="${GARAGE_BUCKETS:-documents templates images}"

echo "[garage-init] waiting for Garage (project=${PROJECT_NAME})..."
"${COMPOSE[@]}" up -d --wait garage

g() {
  "${COMPOSE[@]}" exec -T garage /garage "$@"
}

echo "[garage-init] ensuring single-node layout..."
STATUS="$(g status 2>/dev/null || true)"
NODE_ID="$(printf '%s\n' "$STATUS" | awk '/NO ROLE ASSIGNED/{print $1; exit}')"
if [ -n "${NODE_ID}" ]; then
  echo "[garage-init] assigning layout to ${NODE_ID}"
  g layout assign "${NODE_ID}" -z dc1 -c 1G
  g layout apply --version 1
else
  echo "[garage-init] layout already assigned, skipping"
fi

echo "[garage-init] ensuring access key ${KEY_ID}..."
if ! g key info "${KEY_ID}" >/dev/null 2>&1; then
  g key import --yes -n gate-key "${KEY_ID}" "${KEY_SECRET}" >/dev/null
else
  echo "[garage-init] key already present"
fi

echo "[garage-init] ensuring buckets: ${BUCKETS}"
for bucket in ${BUCKETS}; do
  if ! g bucket info "${bucket}" >/dev/null 2>&1; then
    echo "[garage-init] creating ${bucket}"
    g bucket create "${bucket}"
  else
    echo "[garage-init] ${bucket} already exists"
  fi
  g bucket allow --read --write --owner "${bucket}" --key "${KEY_ID}" >/dev/null
done

echo "[garage-init] done"
g bucket list
