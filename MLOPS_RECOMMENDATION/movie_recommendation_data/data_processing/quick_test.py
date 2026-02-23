#!/usr/bin/env python3
"""
Connectivity check for MLIP infra.

This script:
  1) Starts an SSH tunnel (localhost:9092 -> 128.2.220.241:9092)
  2) Reads from Kafka topic 'movielog16' (read-only)
  3) Calls Movie and User APIs
  4) Cleans up the tunnel

Requires your private key (id_rsa) in the same folder or specify its path.
"""

import subprocess
import socket
import time
import requests
from kafka import KafkaConsumer
from kafka.errors import NoBrokersAvailable
from pathlib import Path

IP = "128.2.220.241"
API_BASE = f"http://{IP}:8080"
TOPIC = "movielog16"
BOOTSTRAP = "localhost:9092"

SSH_USER = "tunnel"
SSH_KEY = str(Path.home() / ".ssh/id_rsa")  # adjust path if needed

SSH_CMD = [
    "ssh",
    "-i", SSH_KEY,                # use private key
    "-o", "StrictHostKeyChecking=no",
    f"{SSH_USER}@{IP}",
    "-L", "9092:localhost:9092",
    "-NT"
]

def start_tunnel():
    """Start SSH tunnel as background process."""
    print(f"Starting SSH tunnel using key {SSH_KEY} ...")
    proc = subprocess.Popen(
        SSH_CMD,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )
    time.sleep(3)  # give tunnel time to establish
    if proc.poll() is not None:
        out, err = proc.communicate()
        raise RuntimeError(f"Tunnel failed:\n{err.decode()}")
    print("Tunnel started (localhost:9092 -> remote:9092)")
    return proc

def stop_tunnel(proc):
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    print("Tunnel closed.")

def check_port(host, port, timeout=3):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False

def check_kafka(bootstrap, topic):
    try:
        consumer = KafkaConsumer(
            topic,
            bootstrap_servers=[bootstrap],
            auto_offset_reset="earliest",
            enable_auto_commit=False,
            consumer_timeout_ms=3000,
            security_protocol="PLAINTEXT",
        )
    except NoBrokersAvailable as e:
        print(f"Kafka: No brokers available ({e})")
        return False
    except Exception as e:
        print(f"Kafka: Failed to connect ({e})")
        return False

    try:
        msgs = consumer.poll(timeout_ms=1500, max_records=3)
        n = sum(len(v) for v in msgs.values())
        if n > 0:
            print(f"Kafka: SUCCESS — got {n} message(s) from '{topic}'")
        else:
            print(f"Kafka: SUCCESS — connected to '{topic}' (no new messages)")
        return True
    finally:
        consumer.close()

def check_api(path, label):
    url = f"{API_BASE}{path}"
    try:
        r = requests.get(url, auth=("tunnel", "mlip-kafka"), timeout=5)
        if r.status_code == 200:
            print(f"{label}: SUCCESS")
            print(f"  sample: {r.json()}")
        else:
            print(f"{label}: HTTP {r.status_code}")
    except Exception as e:
        print(f"{label}: ERROR — {e}")

def main():
    tunnel_proc = None
    try:
        tunnel_proc = start_tunnel()

        if not check_port("localhost", 9092):
            print("Tunnel not reachable on localhost:9092")
            return

        check_kafka(BOOTSTRAP, TOPIC)

        print("\nChecking REST APIs...")
        check_api("/movie/inception+2010", "Movie API (/movie/inception+2010)")
        check_api("/user/1",  "User API (/user/1)")

    finally:
        stop_tunnel(tunnel_proc)

if __name__ == "__main__":
    main()
