import os
import time
import threading
import requests
import hashlib
import re
import logging
from typing import List, Dict, Optional, Tuple

from flask import Flask, Response, request, jsonify
from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST

# -----------------------
# Logging setup
# -----------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("load_balancer")

# -----------------------
# Prometheus metrics
# -----------------------
REQUEST_COUNT    = Counter("lb_requests_total", "Total requests handled by load balancer")
ERROR_COUNT      = Counter("lb_errors_total",   "Total load balancer errors")
LATENCY          = Histogram("lb_request_latency_seconds", "Request latency through load balancer")
HEALTHY_BACKENDS = Gauge("lb_healthy_backends", "Number of healthy backends")
TOTAL_BACKENDS   = Gauge("lb_total_backends",   "Total number of registered backends")

# Per-status response counters (nice for dashboards)
LB_HTTP_RESPONSES_TOTAL = Counter(
    "lb_http_responses_total", "HTTP responses by exact status code", ["code"]
)
LB_HTTP_RESPONSES_GROUPED_TOTAL = Counter(
    "lb_http_responses_grouped_total", "HTTP responses by status class", ["cls"]
)

# -----------------------
# Flask app
# -----------------------
app = Flask(__name__)

@app.after_request
def record_status_metrics(resp: Response):
    """Count every response by exact code and by class (2xx/4xx/5xx)."""
    code = resp.status_code
    LB_HTTP_RESPONSES_TOTAL.labels(code=str(code)).inc()
    LB_HTTP_RESPONSES_GROUPED_TOTAL.labels(cls=f"{code // 100}xx").inc()
    return resp

# -----------------------
# Backend representation
# -----------------------
class Backend:
    def __init__(self, url: str, version: str = "unknown", weight: int = 1):
        self.url = url.rstrip("/")
        self.version = version
        self.weight = weight
        self.healthy = True
        self.last_check = 0.0
        self.failures = 0
        self.successes = 0

    def health_check(self, timeout: float = 1.0) -> bool:
        try:
            r = requests.get(f"{self.url}/health", timeout=timeout)
            ok = (r.status_code == 200)
            if ok:
                self.failures = 0
                self.successes += 1
            else:
                self.failures += 1
            self.healthy = ok
            self.last_check = time.time()
            return ok
        except Exception as e:
            # Timeouts/no route can happen during restarts; keep logs quiet-ish
            if "timeout" not in str(e).lower():
                logger.warning(f"Health check failed for {self.url}: {e}")
            self.failures += 1
            self.healthy = False
            self.last_check = time.time()
            return False

    def to_dict(self) -> Dict:
        return {
            "url": self.url,
            "version": self.version,
            "weight": self.weight,
            "healthy": self.healthy,
            "failures": self.failures,
            "successes": self.successes,
            "last_check": self.last_check,
        }

# -----------------------
# Load balancer
# -----------------------
class LoadBalancer:
    def __init__(self, health_check_interval: float = 10.0, ab_test_enabled: bool = False, ab_split: float = 0.5):
        self.backends: List[Backend] = []
        self.current_index = 0
        self.health_check_interval = health_check_interval
        self.lock = threading.Lock()
        self._stop_health_check = False

        # A/B testing config
        self.ab_test_enabled = ab_test_enabled
        self.ab_split = max(0.0, min(1.0, ab_split))
        self.ab_group_a_tag = os.environ.get("AB_GROUP_A_TAG", "control")
        self.ab_group_b_tag = os.environ.get("AB_GROUP_B_TAG", "treatment")

    def add_backend(self, url: str, version: str = "unknown", weight: int = 1) -> Backend:
        b = Backend(url, version, weight)
        with self.lock:
            self.backends.append(b)
        logger.info(f"Added backend: {url} (version: {version})")
        return b

    def remove_backend(self, url: str):
        with self.lock:
            self.backends = [b for b in self.backends if b.url != url]
        logger.info(f"Removed backend: {url}")

    def get_healthy_backends(self) -> List[Backend]:
        with self.lock:
            return [b for b in self.backends if b.healthy]

    def _hash_user_to_group(self, user_id: str) -> str:
        h = int(hashlib.md5(user_id.encode("utf-8")).hexdigest(), 16)
        threshold = int(self.ab_split * 10000)
        return self.ab_group_b_tag if (h % 10000) < threshold else self.ab_group_a_tag

    def select_backend(self, user_id: Optional[str] = None) -> Tuple[Optional[Backend], str]:
        healthy = self.get_healthy_backends()
        if not healthy:
            return None, "none"

        with self.lock:
            if self.ab_test_enabled and user_id:
                ab_group = self._hash_user_to_group(user_id)

                # Prefer explicit version tags (control/treatment)
                group_backends = [b for b in healthy if b.version == ab_group]

                # Fallback mapping: names that hint v1/v2
                if not group_backends:
                    if ab_group == self.ab_group_a_tag:
                        group_backends = [b for b in healthy if b.version.startswith("v1")]
                    else:
                        group_backends = [b for b in healthy if b.version.startswith("v2")]

                # Final fallback: first ≈ control, second ≈ treatment
                if not group_backends:
                    if ab_group == self.ab_group_a_tag and len(healthy) > 0:
                        group_backends = [healthy[0]]
                    elif ab_group == self.ab_group_b_tag and len(healthy) > 1:
                        group_backends = [healthy[1]]
                    else:
                        group_backends = healthy

                backend = group_backends[self.current_index % len(group_backends)]
                self.current_index = (self.current_index + 1) % len(group_backends)
                return backend, ab_group

            # Round-robin
            backend = healthy[self.current_index % len(healthy)]
            self.current_index = (self.current_index + 1) % len(healthy)
            return backend, "round-robin"

    def check_all_backends(self):
        with self.lock:
            to_check = list(self.backends)
        for b in to_check:
            b.health_check()

    def start_health_checker(self):
        def loop():
            while not self._stop_health_check:
                self.check_all_backends()
                time.sleep(self.health_check_interval)
        t = threading.Thread(target=loop, daemon=True)
        t.start()
        logger.info("Health check thread started (interval=%ss)", self.health_check_interval)

    def stop_health_checker(self):
        self._stop_health_check = True

    def get_status(self) -> Dict:
        with self.lock:
            snapshot = [b.to_dict() for b in self.backends]
            healthy_count = sum(1 for b in self.backends if b.healthy)
            total_count = len(self.backends)
        HEALTHY_BACKENDS.set(healthy_count)
        TOTAL_BACKENDS.set(total_count)
        return {
            "backends": snapshot,
            "healthy_count": healthy_count,
            "total_count": total_count,
            "ab_test": {
                "enabled": self.ab_test_enabled,
                "split": self.ab_split,
                "group_a_tag": self.ab_group_a_tag,
                "group_b_tag": self.ab_group_b_tag,
            },
        }

# -----------------------
# Global LB from env
# -----------------------
ab_enabled = os.environ.get("AB_TEST_ENABLED", "false").lower() == "true"
ab_split = float(os.environ.get("AB_TEST_SPLIT", "0.5"))
lb = LoadBalancer(health_check_interval=10.0, ab_test_enabled=ab_enabled, ab_split=ab_split)

# -----------------------
# Endpoints
# -----------------------
@app.get("/health")
def health():
    if lb.get_healthy_backends():
        return Response("ok", mimetype="text/plain", status=200)
    return Response("no healthy backends", mimetype="text/plain", status=503)

@app.get("/status")
def status():
    try:
        return jsonify(lb.get_status())
    except Exception as e:
        logger.error(f"Error getting status: {e}")
        return jsonify({"error": str(e), "backends": [], "healthy_count": 0, "total_count": 0}), 500

@app.get("/metrics")
def metrics():
    return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)

@app.get("/recommend/<user_id>")
@LATENCY.time()
def recommend(user_id: str):
    REQUEST_COUNT.inc()
    backend, ab_group = lb.select_backend(user_id=user_id)

    if not backend:
        ERROR_COUNT.inc()
        logger.error("No healthy backends available")
        return Response("Service unavailable", mimetype="text/plain", status=503)

    count = request.args.get("count", default=20, type=int)

    try:
        start = time.time()
        upstream = requests.get(
            f"{backend.url}/recommend/{user_id}",
            params={"count": count},
            timeout=30.0
        )
        elapsed_ms = (time.time() - start) * 1000.0

        if lb.ab_test_enabled:
            logger.info(
                "A/B: user_id=%s group=%s backend=%s version=%s status=%s latency_ms=%.2f",
                user_id, ab_group, backend.url, backend.version, upstream.status_code, elapsed_ms
            )

        # Count upstream 5xx as availability-impacting errors
        if 500 <= upstream.status_code < 600:
            ERROR_COUNT.inc()

        resp = Response(upstream.text, mimetype="text/plain", status=upstream.status_code)
        resp.headers["X-Backend"] = backend.url
        if "X-Model-ID" in upstream.headers:
            resp.headers["X-Model-ID"] = upstream.headers["X-Model-ID"]
        if lb.ab_test_enabled:
            resp.headers["X-AB-Group"] = ab_group
            resp.headers["X-Model-Version"] = backend.version
        return resp

    except requests.exceptions.Timeout:
        ERROR_COUNT.inc()
        logger.error("Timeout forwarding to %s", backend.url)
        # Best-effort failover
        alt, alt_group = lb.select_backend(user_id=user_id)
        if alt and alt.url != backend.url:
            try:
                upstream = requests.get(
                    f"{alt.url}/recommend/{user_id}",
                    params={"count": count},
                    timeout=30.0
                )
                if 500 <= upstream.status_code < 600:
                    ERROR_COUNT.inc()
                resp = Response(upstream.text, mimetype="text/plain", status=upstream.status_code)
                resp.headers["X-Backend"] = alt.url
                if "X-Model-ID" in upstream.headers:
                    resp.headers["X-Model-ID"] = upstream.headers["X-Model-ID"]
                if lb.ab_test_enabled:
                    resp.headers["X-AB-Group"] = alt_group
                    resp.headers["X-Model-Version"] = alt.version
                return resp
            except Exception as _:
                pass
        return Response("Request timeout", mimetype="text/plain", status=504)

    except Exception as e:
        ERROR_COUNT.inc()
        logger.error("Error forwarding to %s: %s", backend.url, e)
        # Best-effort failover
        alt, alt_group = lb.select_backend(user_id=user_id)
        if alt and alt.url != backend.url:
            try:
                upstream = requests.get(
                    f"{alt.url}/recommend/{user_id}",
                    params={"count": count},
                    timeout=30.0
                )
                if 500 <= upstream.status_code < 600:
                    ERROR_COUNT.inc()
                resp = Response(upstream.text, mimetype="text/plain", status=upstream.status_code)
                resp.headers["X-Backend"] = alt.url
                if "X-Model-ID" in upstream.headers:
                    resp.headers["X-Model-ID"] = upstream.headers["X-Model-ID"]
                if lb.ab_test_enabled:
                    resp.headers["X-AB-Group"] = alt_group
                    resp.headers["X-Model-Version"] = alt.version
                return resp
            except Exception as _:
                pass
        return Response("Service error", mimetype="text/plain", status=500)

@app.post("/admin/ab-test")
def configure_ab_test():
    data = request.get_json(silent=True) or {}
    enabled = bool(data.get("enabled", False))
    split = float(data.get("split", 0.5))
    group_a_tag = str(data.get("group_a_tag", "control"))
    group_b_tag = str(data.get("group_b_tag", "treatment"))

    with lb.lock:
        lb.ab_test_enabled = enabled
        lb.ab_split = max(0.0, min(1.0, split))
        lb.ab_group_a_tag = group_a_tag
        lb.ab_group_b_tag = group_b_tag

    logger.info("A/B configured: enabled=%s split=%.3f A=%s B=%s",
                enabled, lb.ab_split, group_a_tag, group_b_tag)
    return jsonify({
        "enabled": lb.ab_test_enabled,
        "split": lb.ab_split,
        "group_a_tag": lb.ab_group_a_tag,
        "group_b_tag": lb.ab_group_b_tag
    }), 200

@app.post("/admin/backends")
def add_backend():
    data = request.get_json(silent=True) or {}
    url = data.get("url")
    version = data.get("version", "unknown")
    weight = int(data.get("weight", 1))
    if not url:
        return jsonify({"error": "url required"}), 400
    b = lb.add_backend(url, version, weight)
    return jsonify(b.to_dict()), 201

@app.delete("/admin/backends/<path:url>")
def remove_backend(url: str):
    url = url.replace("%3A", ":").replace("%2F", "/")
    if not url.startswith("http"):
        url = f"http://{url}"
    lb.remove_backend(url)
    return jsonify({"message": f"Backend {url} removed"}), 200

@app.post("/admin/reload-model")
def reload_models():
    """
    Ask all registered backends to reload their current model.

    We fan out POSTs to each backend's /admin/reload-model endpoint and
    return a summary of successes/failures.
    """
    data = request.get_json(silent=True) or {}
    force = bool(data.get("force", False))

    results = []
    # Take a snapshot of backends under the lock, then call them outside
    with lb.lock:
        targets = list(lb.backends)

    for b in targets:
        target_url = f"{b.url}/admin/reload-model"
        try:
            resp = requests.post(
                target_url,
                json={"force": force},
                timeout=5.0,
            )
            ok = (resp.status_code == 200)
            results.append(
                {
                    "backend": b.url,
                    "status": resp.status_code,
                    "ok": ok,
                    "body": resp.text[:200],
                }
            )
            if ok:
                logger.info("Reloaded model on %s (status=%s)", b.url, resp.status_code)
            else:
                logger.warning(
                    "Reload on %s failed (status=%s, body=%s)",
                    b.url,
                    resp.status_code,
                    resp.text[:200],
                )
        except Exception as e:
            logger.error("Error reloading model on %s: %s", b.url, e)
            results.append(
                {
                    "backend": b.url,
                    "status": None,
                    "ok": False,
                    "error": str(e),
                }
            )

    overall_ok = bool(results) and all(r.get("ok") for r in results)
    status_code = 200 if overall_ok else 207  # 207 = Multi-Status / partial success
    return jsonify({"ok": overall_ok, "results": results}), status_code

# -----------------------
# Entry point
# -----------------------
def parse_args():
    import argparse
    p = argparse.ArgumentParser(description="Load balancer for recommendation service")
    p.add_argument("--host", default=os.environ.get("LB_HOST", "0.0.0.0"))
    p.add_argument("--port", type=int, default=int(os.environ.get("LB_PORT", "8082")))
    p.add_argument("--backends", nargs="+", help="Initial backend URLs (space-separated)")
    return p.parse_args()

if __name__ == "__main__":
    args = parse_args()

    # Seed backends from env or CLI
    if args.backends:
        initial_backends = args.backends
    else:
        raw = os.environ.get("BACKENDS", "")
        initial_backends = [b.strip() for b in raw.split(",") if b.strip()]

    for backend_url in initial_backends:
        # Auto-tag for A/B: v1 -> control, v2 -> treatment (fallbacks keep old behavior)
        if "backend-v1" in backend_url or re.search(r"\bv1\b", backend_url):
            version = "control"
        elif "backend-v2" in backend_url or re.search(r"\bv2\b", backend_url):
            version = "treatment"
        else:
            version = "v1"
        lb.add_backend(backend_url, version=version)

    lb.start_health_checker()
    logger.info("Load balancer starting on %s:%s", args.host, args.port)
    logger.info("Backends: %s; AB_ENABLED=%s, SPLIT=%.3f",
                [b.url for b in lb.get_healthy_backends()], os.environ.get("AB_TEST_ENABLED", "false"), float(os.environ.get("AB_TEST_SPLIT", "0.5")))
    app.run(host=args.host, port=args.port, threaded=True)