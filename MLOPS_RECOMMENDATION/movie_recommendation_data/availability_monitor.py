#!/usr/bin/env python3
"""
Availability Monitor for Recommendation Service
Tracks uptime, backend health, and exposes Prometheus metrics.
"""

import time
import requests
from prometheus_client import Counter, Gauge, Histogram, start_http_server

# ------------------- Config -------------------
TARGET_URL = "http://localhost:8082/health"
STATUS_URL = "http://localhost:8082/status"
CHECK_INTERVAL = 30  # seconds
# ------------------------------------------------

# ------------------- Prometheus Metrics -------------------
REQUEST_COUNT = Counter("availability_checks_total", "Total number of health checks made")
SUCCESS_COUNT = Counter("availability_success_total", "Total number of successful health checks (HTTP 200)")
DOWNTIME_COUNT = Counter("availability_downtime_total", "Total number of failed health checks")
UPTIME_RATIO = Gauge("availability_uptime_ratio", "Uptime ratio (0–1)")
CHECK_DURATION = Histogram("availability_check_duration_seconds", "Health check duration in seconds")
BACKENDS_HEALTH = Gauge("backend_health_status", "Health of each backend (1=healthy, 0=unhealthy)", ["backend_url"])
# ----------------------------------------------------------

def check_health():
    """Check load balancer and backend health"""
    start = time.time()
    REQUEST_COUNT.inc()
    try:
        r = requests.get(TARGET_URL, timeout=5)
        healthy = r.status_code == 200
        if healthy:
            SUCCESS_COUNT.inc()
        else:
            DOWNTIME_COUNT.inc()
    except Exception:
        healthy = False
        DOWNTIME_COUNT.inc()
    CHECK_DURATION.observe(time.time() - start)

    # Compute uptime ratio dynamically
    total = REQUEST_COUNT._value.get()
    success = SUCCESS_COUNT._value.get()
    uptime = success / total if total > 0 else 0
    UPTIME_RATIO.set(uptime)

    # Check backend health from /status
    try:
        s = requests.get(STATUS_URL, timeout=5).json()
        for b in s.get("backends", []):
            BACKENDS_HEALTH.labels(backend_url=b["url"]).set(1 if b["healthy"] else 0)
    except Exception:
        pass

    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Health={healthy} | Uptime={uptime:.2%}")
    return healthy

def main():
    print("🚀 Starting Availability Monitor (Prometheus on :8765)")
    start_http_server(8765)
    while True:
        check_health()
        time.sleep(CHECK_INTERVAL)

if __name__ == "__main__":
    main()
