#!/usr/bin/env python3
"""
Telemetry collector:
- Reuses a single Kafka consumer (and optional SSH tunnel)
- Every 10 minutes, consumes for 1 minute
- Writes:
  * data/telemetry/logs/YYYY-MM-DD.log     (human readable)
  * data/telemetry/events/YYYY-MM-DD.jsonl (compact events for evaluation)

Relevant fields kept for evaluation:
  - recommendation: ts, user_id, status, movies (ordered list), response_time_ms
  - watch: ts, user_id, movie_id, minute
  - rating: ts, user_id, movie_id, rating
"""

import os, re, json, time, logging, subprocess
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any
from kafka import KafkaConsumer

ROOT_DIR = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT_DIR / "config.json"

TELEMETRY_DIR = ROOT_DIR / "data" / "telemetry"
EVENTS_DIR = TELEMETRY_DIR / "events"
LOGS_DIR = TELEMETRY_DIR / "logs"
for d in (EVENTS_DIR, LOGS_DIR):
    d.mkdir(parents=True, exist_ok=True)

MODEL_POINTER = ROOT_DIR / "models" / "current_model.txt"
_MODEL_CACHE = {"value": "legacy", "ts": 0.0}  # avoid hitting the filesystem on every log line


def _current_model_id(refresh_seconds: int = 10) -> str:
    now = time.time()
    if now - _MODEL_CACHE["ts"] > refresh_seconds:
        try:
            val = MODEL_POINTER.read_text(encoding="utf-8").strip() or "legacy"
        except Exception:
            val = "legacy"
        _MODEL_CACHE["value"] = val
        _MODEL_CACHE["ts"] = now
    return _MODEL_CACHE["value"]

def _load_config() -> Dict[str, Any]:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def _day_paths() -> tuple[Path, Path]:
    day = datetime.now().strftime("%Y-%m-%d")
    return (LOGS_DIR / f"{day}.log", EVENTS_DIR / f"{day}.jsonl")

def _setup_logger(day_log: Path) -> logging.Logger:
    logger = logging.getLogger("telemetry")
    logger.setLevel(logging.INFO)
    logger.propagate = False                # <- don’t let root handlers swallow/duplicate
    logger.handlers.clear()

    fh = logging.FileHandler(day_log)
    sh = logging.StreamHandler()
    fmt = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
    fh.setFormatter(fmt); sh.setFormatter(fmt)
    logger.addHandler(fh); logger.addHandler(sh)

    # Make kafka-python chatty enough to confirm broker connects
    logging.getLogger("kafka").setLevel(logging.INFO)
    logging.getLogger("kafka.conn").setLevel(logging.INFO)
    return logger

def _append_jsonl(day_jsonl: Path, obj: dict):
    with open(day_jsonl, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj) + "\n")

RE_REC = re.compile(
    r"""^
    (?P<ts>[^,]+),                     # timestamp
    (?P<user_id>[^,]+),                # user_id
    \s*recommendation\ request\ [^,]+, # 'recommendation request <server>,'
    \s*status\s+(?P<status>\d+),       # 'status 200,'
    \s*result:\s+(?P<recs>.+?),\s+     # 'result: m1, m2, ...,'
    (?P<ms>\d+)\s*ms$                  # '74 ms' (response time)
    """,
    re.VERBOSE | re.IGNORECASE,
)
RE_WATCH = re.compile(r"^(.+?),([^,]+),GET /data/m/([^/]+)/(\d+)\.mpg")
RE_RATE  = re.compile(r"^(.+?),([^,]+),GET /rate/([^=]+)=(\d+)")

def _parse_line(line: str) -> Optional[dict]:
    line = line.strip()
    m = RE_REC.match(line)
    if m:
        ts = m.group("ts")
        user_id = m.group("user_id")
        status = int(m.group("status"))
        recs = m.group("recs")
        resp_ms = int(m.group("ms"))
        movie_ids = [x.strip() for x in recs.split(",") if x.strip()][:20]
        return {
            "type": "recommendation",
            "ts": ts,
            "user_id": user_id,
            "status": status,
            "movies": movie_ids,
            "response_time_ms": resp_ms,
            "model_id": _current_model_id(),  # so online metrics can be sliced per model
        }

    m = RE_WATCH.match(line)
    if m:
        ts, user_id, movie_id, minute = m.groups()
        return {
            "type": "watch",
            "ts": ts,
            "user_id": user_id,
            "movie_id": movie_id,
            "minute": int(minute)
        }
    m = RE_RATE.match(line)
    if m:
        ts, user_id, movie_id, rating = m.groups()
        return {
            "type": "rating",
            "ts": ts,
            "user_id": user_id,
            "movie_id": movie_id,
            "rating": int(rating)
        }
    return None

class TelemetryCollector:
    def __init__(self):
        self.cfg = _load_config()
        self.logger = _setup_logger(_day_paths()[0])
        self.consumer: Optional[KafkaConsumer] = None
        self.ssh_proc: Optional[subprocess.Popen] = None

    def _ensure_ssh_tunnel(self):
        ssh_cfg = self.cfg.get("ssh_tunnel", {})
        if not ssh_cfg.get("enabled", False):
            return True
        if self.ssh_proc and self.ssh_proc.poll() is None:
            return True  # already up

        cmd = [
            "ssh",
            "-i", ssh_cfg.get("ssh_key_path", str(Path.home() / ".ssh/id_rsa")),
            "-o", f"StrictHostKeyChecking={ssh_cfg.get('strict_host_key_checking', 'accept-new')}",
            f"{ssh_cfg.get('ssh_user','tunnel')}@{ssh_cfg['ssh_host']}",
            "-L", f"{ssh_cfg.get('local_port',9092)}:localhost:{ssh_cfg.get('remote_port',9092)}",
            "-NT"
        ]
        self.logger.info("Bringing up SSH tunnel for Kafka…")
        try:
            self.ssh_proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            time.sleep(2.5)
            if self.ssh_proc.poll() is None:
                self.logger.info("SSH tunnel established.")
                return True
            out, err = self.ssh_proc.communicate(timeout=3)
            self.logger.error(f"SSH tunnel failed: {err.decode(errors='ignore')}")
            return False
        except Exception as e:
            self.logger.error(f"SSH tunnel exception: {e}")
            return False

    def _ensure_consumer(self):
        if self.consumer:
            return
        bootstrap = self.cfg["kafka"]["bootstrap_local"]
        topic = self.cfg["kafka"]["topic"]
        group_id = self.cfg["kafka"].get("group_id", "telemetry-collector")
        self.logger.info(f"Creating KafkaConsumer topic={topic} bootstrap={bootstrap} group={group_id}")
        self.consumer = KafkaConsumer(
            topic,
            bootstrap_servers=[bootstrap],
            group_id=group_id,
            value_deserializer=lambda m: m.decode("utf-8"),
            auto_offset_reset=self.cfg["kafka"].get("auto_offset_reset", "latest"),
            enable_auto_commit=self.cfg["kafka"].get("enable_auto_commit", True),
            consumer_timeout_ms=1000,
            security_protocol="PLAINTEXT",
        )
        self.logger.info("KafkaConsumer created; waiting for messages…")

    def consume_for(self, seconds: int = 60):
/*************  ✨ Windsurf Command ⭐  *************/
    """
    Consume Kafka messages for specified duration (in seconds).

    Args:
        seconds (int): Duration to consume for, in seconds. Defaults to 60.

    Description:
        Collects Kafka messages for specified duration, saving recommendation, watch, and rating events to a JSON file.
        Prints a "heartbeat" every 5 seconds with the total number of events processed, and the counts of each event type.
        Prints a completion message at the end with the total number of events processed.
    """
/*******  cd1f676e-9453-404f-a5f7-140f20d1d1e3  *******/
        day_log, day_jsonl = _day_paths()
        self.logger = _setup_logger(day_log)
        t_end = time.time() + seconds
        n_total = 0
        last_beat = time.time()
        counts = {"rec": 0, "watch": 0, "rating": 0, "other": 0}

        self.logger.info(f"⏱️ Collecting for {seconds}s…")
        while time.time() < t_end:
            try:
                # poll returns immediately after timeout if no messages
                msgs = self.consumer.poll(timeout_ms=1000)
                for tp, batch in msgs.items():
                    for msg in batch:
                        evt = _parse_line(msg.value)
                        if not evt:
                            counts["other"] += 1
                            continue
                        _append_jsonl(day_jsonl, evt)
                        counts[evt["type"]] = counts.get(evt["type"], 0) + 1
                        n_total += 1

                if time.time() - last_beat > 5:
                    self.logger.info(
                        f"Heartbeat: {n_total} events "
                        f"(rec={counts['recommendation']}, watch={counts['watch']}, "
                        f"rating={counts['rating']}, other={counts['other']})…"
                    )
                    last_beat = time.time()
            except Exception as e:
                self.logger.error(f"Kafka consume error: {e}")
                time.sleep(1.0)

        self.logger.info(f"✅ Telemetry window complete — captured {n_total} events")


    def run_periodically(self, active_seconds: int = 60, interval_minutes: int = 10):
        self.logger.info("Starting telemetry scheduler…")
        if not self._ensure_ssh_tunnel():
            self.logger.error("❌ Could not establish SSH tunnel; telemetry idle.")
            return
        self._ensure_consumer()

        interval_sec = max(60, int(interval_minutes * 60))
        active_sec = max(10, int(active_seconds))
        self.logger.info(f"Schedule: {active_sec}s active every {interval_sec}s")

        while True:
            t0 = time.time()
            try:
                self.consume_for(seconds=active_sec)
            except Exception as e:
                self.logger.error(f"Telemetry cycle error: {e}")
            elapsed = time.time() - t0
            sleep_for = max(0.0, interval_sec - elapsed)
            self.logger.info(f"Sleeping {sleep_for:.1f}s until next collection window…")
            time.sleep(sleep_for)

if __name__ == "__main__":
    TelemetryCollector().run_periodically(active_seconds=60, interval_minutes=10)
