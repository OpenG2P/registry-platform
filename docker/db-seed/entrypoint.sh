#!/bin/sh
set -e

# ──────────────────────────────────────────────────────────────
# OpenG2P Registry DB Seed Entrypoint
#
# Registry database:
#   PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD
#   LOAD_SAMPLE_DATA — "true" to load sample data from openg2p-data (default: "false")
#   LOAD_IMAGES      — "true" to upload sample profile images to the object store, if the registry ships any (default: "false")
#   OPENG2P_DATA_DIR — cloned shared seed data (default: /openg2p-data)
#   MINIO_ENDPOINT, MINIO_ACCESS_KEY, MINIO_SECRET_KEY — MinIO connection
#   MINIO_SECURE     — "true" for HTTPS (default: "false")
#   TEMPLATE_BUCKET_NAME, TEMPLATES_DIR — default bucket "templates" (DocumentBucket.TEMPLATES).
#     The image's templates are always uploaded; an image without any skips it.
#   IMAGE_BUCKET_NAME, IMAGES_DIR — default bucket "documents" (DocumentBucket.DOCUMENTS)
#
# Master Data (read only, through its API — never its database; seeding never
# writes Master Data). Used by a variant's loaders via /seed/mds_client.py:
#   MDS_API_URL, MDS_TOKEN_URL, MDS_CLIENT_ID, MDS_CLIENT_SECRET
#
# AWE database (implementation extension data; optional):
#   AWE_DB_SEED_ENABLED — "true" to seed the AWE Postgres database
#   LOAD_AWE_POLICIES   — "true" to load awe_meta_data approval policies/stages/
#                         approver rules. Defaults to LOAD_SAMPLE_DATA (demo
#                         policies name alex.carter / nina.patel). Functional
#                         gate sets this true without LOAD_SAMPLE_DATA so
#                         intake/CR can resolve AWE policy keys.
#   AWE_PGHOST, AWE_PGPORT, AWE_PGDATABASE, AWE_PGUSER, AWE_PGPASSWORD
#   AWE_CALLBACK_HMAC_SECRET    — callback_secret row + registry staff API
#   AWE_CALLBACK_SECRET_ID        — callback_secret row id (per-release; default "registry")
#   AWE_CALLBACK_CALLER_SERVICE   — full webhook URL for callback_secret.caller_service
# ──────────────────────────────────────────────────────────────

PGPORT="${PGPORT:-5432}"
LOAD_SAMPLE_DATA="${LOAD_SAMPLE_DATA:-false}"
LOAD_IMAGES="${LOAD_IMAGES:-false}"
AWE_DB_SEED_ENABLED="${AWE_DB_SEED_ENABLED:-false}"
# Default matches LOAD_SAMPLE_DATA so helm production stays unchanged.
LOAD_AWE_POLICIES="${LOAD_AWE_POLICIES:-$LOAD_SAMPLE_DATA}"
# Optional seeds an extension ships but not every install wants, as
# /seed/optional/<name>/*.sql — e.g. an activity register a registry offers as
# an option. Comma-separated names; empty runs none.
OPTIONAL_SEEDS="${OPTIONAL_SEEDS:-}"

SEED_DIR="/seed"
META_DATA_DIR="${SEED_DIR}/meta_data"
AWE_META_DATA_DIR="${SEED_DIR}/awe_meta_data"

run_sql_files() {
  dir="$1"
  label="$2"
  db_host="${3:-$PGHOST}"
  db_port="${4:-$PGPORT}"
  db_name="${5:-$PGDATABASE}"
  db_user="${6:-$PGUSER}"
  db_password="${7:-$PGPASSWORD}"

  if [ ! -d "$dir" ]; then
    echo "[db-seed] No ${label} directory found at ${dir}, skipping."
    return
  fi

  sql_files=$(find "$dir" -name '*.sql' -type f | sort)
  if [ -z "$sql_files" ]; then
    echo "[db-seed] No SQL files found in ${dir}, skipping."
    return
  fi

  echo "[db-seed] Running ${label} on ${db_name}@${db_host}:${db_port} ..."
  # Prefix PG* for this psql only. Exporting would leak AWE DSN into later
  # Python loaders that read PGDATABASE as the registry.
  for f in $sql_files; do
    echo "[db-seed]   -> $(basename "$f")"
    PGHOST="$db_host" PGPORT="$db_port" PGDATABASE="$db_name" PGUSER="$db_user" PGPASSWORD="$db_password" \
      psql -v ON_ERROR_STOP=0 -f "$f"
  done
  echo "[db-seed] ${label} completed."
}

run_callback_secret() {
  tpl="${AWE_META_DATA_DIR}/40_callback_secret.sql.tpl"
  if [ ! -f "$tpl" ]; then
    return
  fi
  if [ -z "$AWE_CALLBACK_HMAC_SECRET" ]; then
    echo "[db-seed] AWE_CALLBACK_HMAC_SECRET unset — skipping callback_secret."
    return
  fi
  if [ -z "$AWE_CALLBACK_CALLER_SERVICE" ]; then
    echo "[db-seed] AWE_CALLBACK_CALLER_SERVICE unset — skipping callback_secret."
    return
  fi
  # Callback-secret row id — per registry instance. Passed by the db-seed Job
  # from the chart's global.aweCallbackSecretId; defaults to "registry" so the
  # image stays backward-compatible if the env is unset.
  AWE_CALLBACK_SECRET_ID="${AWE_CALLBACK_SECRET_ID:-registry}"
  echo "[db-seed]   -> callback_secret (AWE DB, from template) id=${AWE_CALLBACK_SECRET_ID} caller_service=${AWE_CALLBACK_CALLER_SERVICE}"
  export AWE_CALLBACK_HMAC_SECRET AWE_CALLBACK_SECRET_ID AWE_CALLBACK_CALLER_SERVICE
  # PG* must prefix `psql`, not `envsubst` — a pipeline only applies env to the
  # left-hand command, so the old form inserted into the registry DB by mistake.
  envsubst '${AWE_CALLBACK_HMAC_SECRET} ${AWE_CALLBACK_SECRET_ID} ${AWE_CALLBACK_CALLER_SERVICE}' < "$tpl" | \
    PGHOST="${AWE_PGHOST}" PGPORT="${AWE_PGPORT:-5432}" PGDATABASE="${AWE_PGDATABASE}" \
    PGUSER="${AWE_PGUSER}" PGPASSWORD="${AWE_PGPASSWORD}" \
    psql -v ON_ERROR_STOP=0 -f -
}

echo "============================================="
echo " OpenG2P Registry DB Seed"
echo " Extension : ${EXTENSION_FOLDER:-unknown}"
echo " Registry DB : ${PGDATABASE}@${PGHOST}:${PGPORT}"
echo " Master Data : ${MDS_API_URL:-unset} (API)"
echo " AWE DB seed : ${AWE_DB_SEED_ENABLED}"
echo " Sample data : ${LOAD_SAMPLE_DATA}"
echo " Images      : ${LOAD_IMAGES}"
echo " Optional    : ${OPTIONAL_SEEDS:-none}"
echo "============================================="

# 1. Registry meta_data (includes awe-integration mappings under meta_data/)
run_sql_files "$META_DATA_DIR" "meta-data"

# 1b. Optional seeds named in OPTIONAL_SEEDS, after meta_data (they may refer to
#     registers it created).
for name in $(echo "$OPTIONAL_SEEDS" | tr ',' ' '); do
  if [ -d "${SEED_DIR}/optional/${name}" ]; then
    run_sql_files "${SEED_DIR}/optional/${name}" "optional seed '${name}'"
  else
    echo "[db-seed] WARNING: optional seed '${name}' not found under ${SEED_DIR}/optional"
  fi
done

# 2. Optionally load sample data.
#
# The loader is NOT part of this image. Sample data is written against a specific
# register's schema — the tables and the seed JSON both belong to a variant — so
# each variant ships its own /seed/load_sample_data.py. The platform owns the
# HOOK and the ordering, not the loader. A base install has no sample data at all
# (loadSampleData=false, no seed-data), which is deliberate.
if [ "$LOAD_SAMPLE_DATA" = "true" ]; then
  # The demo staff users first: the sample approval policies and the sample
  # intake flow name them. Sample data only; a production install has none.
  echo "[db-seed] Creating the demo staff users ..."
  python3 /seed/create_sample_staff_users.py
  if [ -f /seed/load_sample_data.py ]; then
    echo "[db-seed] Loading sample data ..."
    python3 /seed/load_sample_data.py
  else
    echo "[db-seed] ERROR: LOAD_SAMPLE_DATA=true but this image ships no" \
         "/seed/load_sample_data.py. Sample data is variant-specific — use a" \
         "registry variant's db-seed image, or set loadSampleData=false." >&2
    exit 1
  fi
else
  echo "[db-seed] Skipping sample data (LOAD_SAMPLE_DATA=${LOAD_SAMPLE_DATA})."
fi

# 3. Optionally upload profile images to the object store. Variant-supplied, same
#    as above: the images are linked to the sample records that loader created.
#    Not every registry ships sample images (e.g. an activity register), so a
#    missing uploader is skipped with a warning rather than failing the seed.
if [ "$LOAD_IMAGES" = "true" ]; then
  if [ -f /seed/upload_images.py ]; then
    echo "[db-seed] Uploading profile images to the object store ..."
    python3 /seed/upload_images.py
  else
    echo "[db-seed] WARNING: LOAD_IMAGES=true but this registry ships no sample" \
         "images (/seed/upload_images.py). Skipping image upload." >&2
  fi
else
  echo "[db-seed] Skipping image upload (LOAD_IMAGES=${LOAD_IMAGES})."
fi

# 4. Upload the image's Jinja templates to the object store (object key =
#    filename). Always: the seeded meta-data points at them, and a record
#    without its template cannot be rendered. An image without templates skips.
python3 /seed/upload_templates.py

# 5. AWE database (when AWE is on).
#    - The callback secret, always: AWE needs it to call this release back.
#    - The approval policies (awe_meta_data/*.sql: policies, stages, approver
#      rules) when LOAD_AWE_POLICIES=true (defaults to LOAD_SAMPLE_DATA): they
#      name the demo approvers. In production the policies are set up in AWE's
#      admin portal, under the policy keys the registry's awe-integration
#      meta-data binds its forms and change requests to; until then a
#      submission is refused with AWE's "No active policy" error. Existing
#      policies are never changed.
if [ "$AWE_DB_SEED_ENABLED" = "true" ]; then
  if [ -z "$AWE_PGDATABASE" ] || [ -z "$AWE_PGHOST" ]; then
    echo "[db-seed] AWE_DB_SEED_ENABLED but AWE DB env incomplete — skipping AWE seed."
  else
    echo "---------------------------------------------"
    echo " AWE DB : ${AWE_PGDATABASE}@${AWE_PGHOST}:${AWE_PGPORT:-5432}"
    echo "---------------------------------------------"
    if [ "$LOAD_AWE_POLICIES" = "true" ]; then
      run_sql_files "$AWE_META_DATA_DIR" "AWE sample approval policies" \
        "$AWE_PGHOST" "${AWE_PGPORT:-5432}" "$AWE_PGDATABASE" "$AWE_PGUSER" "$AWE_PGPASSWORD"
    else
      echo "[db-seed] Skipping the sample approval policies (LOAD_AWE_POLICIES=${LOAD_AWE_POLICIES}):" \
           "set the policies up in AWE's admin portal."
    fi
    run_callback_secret
  fi
fi

echo "[db-seed] Done."
