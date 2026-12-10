# Benchmarks

Method, raw logs, and results for the numbers in the main README.

## Method

`bench_qwen4.py <unit> <port> <outdir> [parallel]` measures one model unit as it runs in production:
- Same unit file, same flags, same start guard; nothing is changed for the benchmark.
- It refuses to run if the unit is already active or ComfyUI is busy. It aborts if a ComfyUI job appears.
- The unit is always stopped at the end.

What it measures:
- **Cold load:** time from `systemctl --user start` until `/health` returns 200. The guard check is included.
- **Prompt and generation speed:** the `timings` block llama-server returns.
- **Test conditions:**
  - fixed prompt of 493 tokens (after the chat template)
  - 256 generated tokens with `ignore_eos`
  - `cache_prompt: false`
  - reasoning off
  - one warm-up request, then 3 counted runs
- **Aggregate generation:** 4 identical-shape requests at once against `--parallel 4`; 3 runs. Aggregate = total generated tokens / wall time.
- **Stop time:** `systemctl --user stop` duration.
- **Power and memory:** `tegrastats --interval 500` logged alongside the run.
  - `analyze_tegrastats.py` splits the log into phases using the timestamps in `results.json`.
  - Power is the sum of the three rails tegrastats reports (VDD_GPU_SOC, VDD_CPU_CV, VIN_SYS_5V0). This is the module's own measurement, not wall power.

## Files

- `raw-qwen4/results.json` (and `stdout.json`): everything the script measured, with phase timestamps.
- `raw-qwen4/tegrastats.log`: the full tegrastats log for the run (local time).
- `raw-qwen4/power.json`: output of `analyze_tegrastats.py`.

## Caveats

- **Page cache:** the 37 GB model file may have been partly in the page cache from an earlier run that day, so the cold load is a best case for a warm disk cache.
- **Sample size:** one board, one evening, 3 runs each. Treat the numbers as indicative.
