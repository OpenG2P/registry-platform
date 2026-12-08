#!/usr/bin/env bash
# Ensure gate S3 buckets exist and the default Garage key can read/write them.
# Garage's image is distroless (no shell), so this runs `garage` via compose exec.
#
# Usage (from repo root or this directory):
#   ./functional-testing/docker/compose-garage-init.sh
#   FUNC_COMPOSE_PROJECT=myproj ./functional-testing/docker/compose-garage-init.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
COMPOSE_FILE="${ROOT}/functional-testing/docker/docker-compose.gate.yaml"
PROJECT_NAME="${FUNC_COMPOSE_PROJECT:-func-gate-rp}"
COMPOSE=(docker compose -p "${PROJECT_NAME}" -f "${COMPOSE_FILE}")

# Must match x-s3-access-key in docker-compose.gate.yaml
KEY_ID="${GARAGE_DEFAULT_ACCESS_KEY:-GK0123456789abcdef0123456789abcdef}"

echo "[garage-init] waiting for Garage (project=${PROJECT_NAME})..."
"${COMPOSE[@]}" up -d --wait garage

g() {
  "${COMPOSE[@]}" exec -T garage /garage "$@"
}

echo "[garage-init] ensuring buckets documents, templates, images..."
for bucket in documents templates images; do
  if ! g bucket info "$bucket" >/dev/null 2>&1; then
    echo "[garage-init] creating $bucket"
    g bucket create "$bucket"
  else
    echo "[garage-init] $bucket already exists"
  fi
  g bucket allow --read --write --owner "$bucket" --key "$KEY_ID" >/dev/null
done

echo "[garage-init] done"
g bucket list
