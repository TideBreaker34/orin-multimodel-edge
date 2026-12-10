#!/usr/bin/env python3
"""Benchmark one llama-server model unit on a Jetson AGX Orin, then put it back the way it was.

What it measures (3 runs each, fixed prompt, reasoning off):
  - cold load: `systemctl --user start <unit>` until /health answers 200
  - prompt processing tok/s and single-stream generation tok/s (llama-server `timings`)
  - aggregate generation tok/s with N concurrent requests (server started with --parallel N)
  - stop time
  - memory and board power: tegrastats is logged alongside (see the .tegrastats.log file)

Safety: refuses to run if the unit is already active or a ComfyUI job is queued/running, aborts and stops
the unit if a ComfyUI job appears mid-run, and always stops the unit at the end if it was not active before.
It never changes flags, power mode or configs; the unit's own start guard still decides whether it may load.

Usage: bench_qwen4.py <unit> <port> <outdir> [parallel]
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

COMFY = "http://127.0.0.1:8188/queue"
RUNS = 3
N_PREDICT = 256
# Fixed, neutral prompt (~450 tokens of context + an instruction).
CONTEXT = " ".join(
    f"Section {i}: A unified-memory system shares one pool of RAM between the CPU and the GPU, so model "
    f"weights, the KV cache and every other process compete for the same bytes." for i in range(1, 13))
PROMPT = CONTEXT + "\n\nIn about 200 words, explain to a new engineer how to budget memory on such a system."

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def comfy_busy() -> bool:
    try:
        with opener.open(COMFY, timeout=3) as r:
            d = json.loads(r.read(1 << 20))
        return bool(d.get("queue_running") or d.get("queue_pending"))
    except OSError:
        return False  # ComfyUI not running


def active(unit: str) -> bool:
    return subprocess.run(["systemctl", "--user", "is-active", "--quiet", unit]).returncode == 0


def health(port: int) -> bool:
    try:
        with opener.open(f"http://127.0.0.1:{port}/health", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def ask(port: int, seed: int) -> dict:
    body = json.dumps({
        "messages": [{"role": "user", "content": PROMPT}],
        "max_tokens": N_PREDICT, "temperature": 0.6, "seed": seed, "cache_prompt": False,
        "chat_template_kwargs": {"enable_thinking": False},  # reasoning off
        "ignore_eos": True,  # always generate exactly N_PREDICT tokens so runs are comparable
    }).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", body,
                                 {"Content-Type": "application/json"})
    with opener.open(req, timeout=600) as r:
        return json.loads(r.read())["timings"]


class Abort(Exception):
    pass


def check_comfy():
    if comfy_busy():
        raise Abort("ComfyUI job appeared")


def main(unit: str, port: int, outdir: Path, parallel: int) -> int:
    outdir.mkdir(parents=True, exist_ok=True)
    res = {"unit": unit, "runs": RUNS, "n_predict": N_PREDICT, "parallel": parallel}
    if active(unit):
        print("unit already active; not benchmarking a live server", file=sys.stderr)
        return 1
    if comfy_busy():
        print("ComfyUI busy; not starting", file=sys.stderr)
        return 1
    ts = subprocess.Popen(["tegrastats", "--interval", "500"], stdout=open(outdir / "tegrastats.log", "w"),
                          stderr=subprocess.DEVNULL)
    marks = []

    def mark(label):
        marks.append({"t": time.time(), "label": label})

    try:
        time.sleep(5)
        mark("idle-before-load")
        t0 = time.time()
        if subprocess.run(["systemctl", "--user", "start", unit]).returncode != 0:
            raise Abort("unit start refused (see its start guard)")
        while not health(port):
            check_comfy()
            if time.time() - t0 > 400:
                raise Abort("no /health within 400 s")
            time.sleep(0.5)
        res["cold_load_s"] = round(time.time() - t0, 1)
        mark("loaded")
        time.sleep(5)
        mark("idle-loaded")
        ask(port, 0)  # warm-up, not counted

        single = []
        for i in range(RUNS):
            check_comfy()
            mark(f"single-{i}-start")
            t = ask(port, i + 1)
            mark(f"single-{i}-end")
            single.append({"prompt_n": t["prompt_n"], "prompt_tok_s": round(t["prompt_per_second"], 1),
                           "gen_n": t["predicted_n"], "gen_tok_s": round(t["predicted_per_second"], 2)})
        res["single"] = single

        agg = []
        for i in range(RUNS):
            check_comfy()
            out, errs = [], []

            def worker(seed):
                try:
                    out.append(ask(port, seed))
                except Exception as e:  # noqa: BLE001
                    errs.append(repr(e))

            th = [threading.Thread(target=worker, args=(100 + i * 10 + k,)) for k in range(parallel)]
            mark(f"parallel-{i}-start")
            w0 = time.time()
            [x.start() for x in th]
            [x.join() for x in th]
            wall = time.time() - w0
            mark(f"parallel-{i}-end")
            if errs:
                raise Abort(f"parallel request failed: {errs[0]}")
            toks = sum(t["predicted_n"] for t in out)
            agg.append({"requests": parallel, "gen_tokens": toks, "wall_s": round(wall, 1),
                        "aggregate_gen_tok_s": round(toks / wall, 1),
                        "per_stream_gen_tok_s": [round(t["predicted_per_second"], 2) for t in out]})
        res["parallel_runs"] = agg
    except Abort as e:
        res["aborted"] = str(e)
    finally:
        s0 = time.time()
        subprocess.run(["systemctl", "--user", "stop", unit])
        res["stop_s"] = round(time.time() - s0, 1)
        mark("stopped")
        time.sleep(5)
        mark("idle-after-stop")
        ts.terminate()
        res["unit_active_after"] = active(unit)
        res["marks"] = marks
        (outdir / "results.json").write_text(json.dumps(res, indent=1))
        print(json.dumps({k: v for k, v in res.items() if k != "marks"}, indent=1))
    return 0 if "aborted" not in res else 2


if __name__ == "__main__":
    a = sys.argv[1:]
    sys.exit(main(a[0], int(a[1]), Path(a[2]), int(a[3]) if len(a) > 3 else 4))
