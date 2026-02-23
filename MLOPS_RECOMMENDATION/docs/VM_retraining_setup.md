# VM Retraining & Versioning Checklist

Use this when configuring the course VM. All paths assume the repo root (`group-project-f25-deploy-hard/`).

## 1. Environment Prep
1. Pull latest `main` / feature branch.
2. Create/activate the virtualenv (once per VM):
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r movie_recommendation_data/requirements.txt
   ```
3. Update `config.json` with the VM’s SSH key path if needed.

## 2. Prime the SQLite DB
1. Start the SSH tunnel to Kafka in another tmux pane.
2. Collect a small window of events:
   ```bash
   cd movie_recommendation_data
   python - <<'PY'
   from data_processing.data_collection_system import DataCollectionSystem
   collector = DataCollectionSystem()
   collector.collect_kafka_stream(duration_hours=0.01)  # ~36 seconds
   PY
   ```
3. Optionally run `collector.batch_collect_metadata()` / `export_datasets()` if the DB was empty.

## 3. Clean Slate (optional but recommended)
```bash
rm -f movie_recommendation_data/models/model_registry.json \
      movie_recommendation_data/models/current_model.txt \
      movie_recommendation_data/models/baseline_metrics.json
rm -rf movie_recommendation_data/models/releases/*
rm -rf logs/retrain/*
```
Ensures VM artifacts are independent of laptop runs.

## 4. Manual Shakedown
```bash
python scripts/run_retrain.py --lookback-days 3 --no-auto-promote
python -m movie_recommendation_data.models.registry list
```
Verify:
- `movie_recommendation_data/models/releases/<model_id>/` contains the `.pkl`, `eval_*.json`, and `data_manifest.json`.
- `logs/retrain/<model_id>.log` captures stdout/stderr.

Promote once metrics look healthy:
```bash
python -m movie_recommendation_data.models.registry promote --model-id <MODEL_ID>
```
Restart `serve.py` (or redeploy container) so it reads the refreshed `current_model.txt`.

## 5. Cron / Systemd Automation
Example cron entry (every 48h):
```
0 */48 * * * cd /path/to/repo && source .venv/bin/activate && LOOKBACK_DAYS=3 python scripts/run_retrain.py >> logs/retrain/cron.out 2>&1
```
Adjust cadence as needed; ensure the cron user can access the SSH key for Kafka.

## 6. Telemetry & Monitoring Spot-Check
1. Start the service (`python movie_recommendation_data/serve.py --host 0.0.0.0 --port 8082`) and hit `/health` → `ok model=<id>`.
2. Run `python -m movie_recommendation_data.telemetry.collect` for a few minutes, then `python -m movie_recommendation_data.telemetry.evaluate` to confirm per-model metrics appear under `reports/telemetry_eval_*.json`.

## 7. Files to Keep off Git
- `movie_recommendation_data/models/model_registry.json`
- `movie_recommendation_data/models/current_model.txt`
- `movie_recommendation_data/models/baseline_metrics.json`
- `movie_recommendation_data/models/releases/`
- `logs/retrain/`
Ensure these remain ignored (already listed in `.gitignore`) before committing.
