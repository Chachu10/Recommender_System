# pipeline/retrain.py
from __future__ import annotations
import os, time, logging, subprocess
import schedule
from datetime import datetime

# How often to retrain (minutes). Override via env: RETRAIN_EVERY_MIN=360
INTERVAL_MIN = int(os.getenv("RETRAIN_EVERY_MIN", "360"))

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(message)s",
)

def retrain_once() -> int:
    logging.info("retrain start")
    cmd = ["python", "-m", "pipeline.cli", "run-all"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.stdout:
        logging.info(proc.stdout.strip())
    if proc.returncode != 0:
        logging.error(proc.stderr.strip())
        logging.error("retrain failed rc=%s", proc.returncode)
    else:
        logging.info("retrain finished OK")
    return proc.returncode

def main():
    # run immediately once, then on schedule
    retrain_once()
    schedule.every(INTERVAL_MIN).minutes.do(retrain_once)
    logging.info("scheduler active: every %s minutes", INTERVAL_MIN)
    while True:
        schedule.run_pending()
        time.sleep(1)

if __name__ == "__main__":
    main()
