#!/usr/bin/env python3
"""Start guard for edge stack's own model servers (ExecStartPre of edge-*.service).

Usage: model-guard <qwen|gemma|qwen4>
Exit 0 = may start. Exit 1 = refused: the reason is printed to stderr (journal) and written to
var/models/guard-last.json, which a dashboard can show. Every refusal is visible, never silent.

Refuses when:
- another model server holds the memory: other model units you list in EXTERNAL_UNITS, or
  anything listening on the ports in EXTERNAL_PORTS
- exclusivity: qwen4 runs alone (refuses while edge-qwen or edge-gemma is up), and
  qwen/gemma refuse while edge-qwen4 is up
- ComfyUI has a running or queued job (http://127.0.0.1:8188/queue)
- MemAvailable is below the role's threshold (model file size + margin)
"""
from __future__ import annotations

import datetime as dt
import json
import socket
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "var" / "models" / "guard-last.json"
GIB = 1024 ** 3
# Minimum MemAvailable at start, in GiB: weights + context + a safety margin.
MIN_FREE_GIB = {"qwen": 34, "gemma": 10, "qwen4": 41}
EXTERNAL_UNITS = ("other-llm-a.service", "other-llm-b.service")
EXTERNAL_PORTS = (11510, 11511)
OWN = {"qwen": ("edge-qwen.service", 11520), "gemma": ("edge-gemma.service", 11521),
       "qwen4": ("edge-qwen4.service", 11522)}
EXCLUSIVE = {"qwen4": ("qwen", "gemma"), "qwen": ("qwen4",), "gemma": ("qwen4",)}
COMFY_QUEUE = "http://127.0.0.1:8188/queue"


def unit_active(unit: str) -> bool:
    r = subprocess.run(["systemctl", "--user", "is-active", "--quiet", unit], timeout=10)
    return r.returncode == 0


def port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def comfy_jobs():
    """Running + queued ComfyUI jobs; 0 if ComfyUI is not running; None if it answers unreadably."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(COMFY_QUEUE, timeout=3) as r:
            d = json.loads(r.read(1 << 20))
        return len(d.get("queue_running", [])) + len(d.get("queue_pending", []))
    except (ConnectionRefusedError, socket.timeout):
        return 0
    except OSError as exc:
        if isinstance(getattr(exc, "reason", None), ConnectionRefusedError):
            return 0
        return None
    except ValueError:
        return None


def mem_available_gib() -> float:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) * 1024 / GIB
    raise RuntimeError("MemAvailable missing")


def check(role: str) -> list:
    reasons = []
    for u in EXTERNAL_UNITS:
        if unit_active(u):
            reasons.append(f"external model server {u} is running; stop it first")
    for p in EXTERNAL_PORTS:
        if port_open(p):
            reasons.append(f"another model server is listening on :{p}")
    for other in EXCLUSIVE[role]:
        unit, port = OWN[other]
        if unit_active(unit) or port_open(port):
            reasons.append(f"{unit} is running; {'Qwen4 runs alone' if role == 'qwen4' else 'Qwen4 must be stopped first'}")
    jobs = comfy_jobs()
    if jobs is None:
        reasons.append("ComfyUI queue unreadable; refusing to be safe")
    elif jobs:
        reasons.append(f"ComfyUI has {jobs} running/queued job(s)")
    free = mem_available_gib()
    if free < MIN_FREE_GIB[role]:
        reasons.append(f"only {free:.1f} GiB free; {role} needs {MIN_FREE_GIB[role]} GiB")
    return reasons


def main(argv: list) -> int:
    if len(argv) != 1 or argv[0] not in OWN:
        print("usage: model-guard <qwen|gemma|qwen4>", file=sys.stderr)
        return 2
    role = argv[0]
    try:
        reasons = check(role)
    except Exception as exc:  # noqa: BLE001 - fail closed
        reasons = [f"guard error: {type(exc).__name__}: {exc}"]
    rec = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "role": role,
           "unit": OWN[role][0], "allowed": not reasons, "reasons": reasons}
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(rec, indent=1))
        tmp.replace(STATE)
    except OSError:
        pass
    if reasons:
        print(f"REFUSED {OWN[role][0]}: " + "; ".join(reasons), file=sys.stderr)
        return 1
    print(f"allowed {OWN[role][0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
