#!/usr/bin/env bash
set -euo pipefail

echo "[retrainer] starting at $(date -u +"%Y-%m-%dT%H:%M:%SZ")"

LOOKBACK_DAYS=${LOOKBACK_DAYS:-1}
COLLECT_DURATION_HOURS=${COLLECT_DURATION_HOURS:-0.05}
SKIP_COLLECTION=${SKIP_COLLECTION:-0}
RETRAIN_LOG_DIR=${RETRAIN_LOG_DIR:-/app/logs/retrain}
IGNORE_DRIFT_ERRORS=${IGNORE_DRIFT_ERRORS:-0}

# NEW: control whether to auto-reload backends and which ones
AUTO_RELOAD_BACKENDS=${AUTO_RELOAD_BACKENDS:-1}
BACKEND_RELOAD_TARGETS=${BACKEND_RELOAD_TARGETS:-"http://backend-v1:8082 http://backend-v2:8082"}

mkdir -p "$RETRAIN_LOG_DIR"
LOG_FILE="$RETRAIN_LOG_DIR/retrainer_$(date -u +"%Y%m%d-%H%M%S").log"
echo "[retrainer] logging to $LOG_FILE"

# Mirror stdout/stderr into the log file while preserving console output
exec > >(tee -a "$LOG_FILE") 2>&1

if [[ "$SKIP_COLLECTION" != "1" ]]; then
  echo "[retrainer] collecting fresh events (duration=${COLLECT_DURATION_HOURS}h)..."
  python data_processing/data_collection_system.py \
    --duration-hours "$COLLECT_DURATION_HOURS"
else
  echo "[retrainer] skipping collection step (SKIP_COLLECTION=1)"
fi

echo "[retrainer] launching training with lookback=${LOOKBACK_DAYS}d"
EXTRA_ARGS=()
if [[ "$IGNORE_DRIFT_ERRORS" == "1" ]]; then
  EXTRA_ARGS+=("--ignore-drift-errors")
fi
python scripts/run_retrain.py --lookback-days "$LOOKBACK_DAYS" "${EXTRA_ARGS[@]}"

# NEW: after successful retrain, ask backends to reload model if it changed
if [[ "$AUTO_RELOAD_BACKENDS" == "1" ]]; then
  echo "[retrainer] attempting to hot-reload models on backends..."
  for target in $BACKEND_RELOAD_TARGETS; do
    echo "[retrainer] POST ${target}/admin/reload-model"
    # Guard with || so set -e doesn't kill the script if one backend is down
    curl -sS -X POST "${target}/admin/reload-model" \
      --max-time 5 \
      -H "Content-Type: application/json" \
      -d '{"force": false}' \
      || echo "[retrainer] WARNING: reload call failed for ${target}"
  done
else
  echo "[retrainer] AUTO_RELOAD_BACKENDS=0, skipping backend reload calls"
fi

echo "[retrainer] completed at $(date -u +"%Y-%m-%dT%H:%M:%SZ")"
