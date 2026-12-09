#!/usr/bin/env bash
# Run the registry's smoke checks in-cluster (post-install/post-upgrade hook, or
# on demand). They create no data and need nothing beyond the registry itself.
#
#   SANITY_FAIL_ON_ERROR=true (default) -> propagate pytest's exit code, so a
#                       failing suite fails the Job and the install/upgrade.
#                       false      -> always exit 0 (opt-out; read the logs).
#   SANITY_READINESS_TIMEOUT (default 180) -> wait for partner-api /ping first.
set -o pipefail
cd /app

# --- wait for the partner-api to be reachable before running ---
# As a post-install Helm hook this Job can fire before the registry pods are
# Ready.
python - <<'PY'
import os, time
import httpx

verify = (os.environ.get("SANITY_VERIFY_TLS", "true").lower() not in ("false", "0", "no"))
deadline = time.time() + int(os.environ.get("SANITY_READINESS_TIMEOUT", "180"))
partner = (os.environ.get("SANITY_PARTNER_BASE_URL") or "").rstrip("/")
if partner:
    url = partner + "/ping"
    while time.time() < deadline:
        try:
            if httpx.get(url, timeout=10, verify=verify).status_code == 200:
                print(f"[sanity] partner-api ready at {url}")
                break
        except Exception:
            pass
        time.sleep(5)
    else:
        print(f"[sanity] partner-api not ready after wait ({url}); running anyway")
PY

# The smoke file by name, not the whole tests/ folder: a registry image built on
# this one may still carry test files of its own from the old e2e tier, which
# would fail to import here.
echo "[sanity] running smoke checks"
pytest tests/test_smoke.py "$@"
rc=$?

# Default is to FAIL. A sanity run that cannot verify the registry must not be
# reported as a healthy deploy.
if [ "${SANITY_FAIL_ON_ERROR:-true}" = "false" ]; then
  echo "[sanity] SANITY_FAIL_ON_ERROR=false -> exiting 0 (deploy not affected). pytest rc=${rc}"
  exit 0
fi
exit $rc
