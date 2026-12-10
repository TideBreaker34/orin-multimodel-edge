#!/usr/bin/env python3
"""Join a tegrastats log with the phase marks in results.json.

Per phase: mean/max of the three power rails tegrastats reports on AGX Orin (VDD_GPU_SOC, VDD_CPU_CV,
VIN_SYS_5V0), their sum, GPU load, and RAM used. The rail sum is the module's own measurement, not
wall power; a wall meter will read higher (carrier board, fan, NVMe, PSU losses).

Usage: analyze_tegrastats.py <tegrastats.log> <results.json>   (log timestamps are local time)
"""
import datetime as dt
import json
import re
import statistics as st
import sys

LINE = re.compile(r"^(\d\d-\d\d-\d{4} \d\d:\d\d:\d\d) RAM (\d+)/(\d+)MB.*?GR3D_FREQ (\d+)%.*?"
                  r"VDD_GPU_SOC (\d+)mW/\d+mW VDD_CPU_CV (\d+)mW/\d+mW VIN_SYS_5V0 (\d+)mW")


def main(log, res_path):
    rows = []
    for line in open(log):
        m = LINE.search(line)
        if m:
            t = dt.datetime.strptime(m[1], "%m-%d-%Y %H:%M:%S").timestamp()
            rows.append((t, int(m[2]), int(m[4]), int(m[5]), int(m[6]), int(m[7])))
    marks = json.load(open(res_path))["marks"]
    phases = {"idle, no model": ("idle-before-load", "loaded"),
              "loaded, incl. warm-up request": ("idle-loaded", None),
              "single-stream generation": ("single-0-start", "single-2-end"),
              "4 parallel requests": ("parallel-0-start", "parallel-2-end"),
              "after stop": ("stopped", "idle-after-stop")}
    at = {m["label"]: m["t"] for m in marks}
    out = {}
    for name, (a, b) in phases.items():
        if a not in at:
            continue
        lo = at[a]
        hi = at[b] if b in at else lo + 5
        sel = [r for r in rows if lo <= r[0] <= hi]
        if name == "idle, no model":  # only the 5 s before the load started
            sel = [r for r in rows if lo - 5 <= r[0] <= lo]
        if not sel:
            continue
        tot = [r[3] + r[4] + r[5] for r in sel]
        out[name] = {"samples": len(sel), "ram_used_mb_max": max(r[1] for r in sel),
                     "gpu_load_pct_mean": round(st.mean(r[2] for r in sel)),
                     "gpu_soc_w_mean": round(st.mean(r[3] for r in sel) / 1000, 1),
                     "cpu_cv_w_mean": round(st.mean(r[4] for r in sel) / 1000, 1),
                     "sys5v_w_mean": round(st.mean(r[5] for r in sel) / 1000, 1),
                     "rails_sum_w_mean": round(st.mean(tot) / 1000, 1),
                     "rails_sum_w_max": round(max(tot) / 1000, 1)}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
