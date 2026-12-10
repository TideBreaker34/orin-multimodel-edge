# Memory budget

Numbers from this board (62,828 MB visible to Linux).

| Model | File | Guard minimum `MemAvailable` at start | Fits together with |
|---|---|---|---|
| Qwen3.6-35B-A3B Q6_K_P, 131k ctx, q8_0 KV | 30.6 GB | 34 GiB | Gemma |
| Gemma 4 12B QAT q4_0, 65k ctx, q8_0 KV | 7.0 GB | 10 GiB | Qwen3.6 |
| Qwen4-35B-A3B Q4_K_M, 32k ctx × 4 slots, q8_0 KV | 37.3 GB | 41 GiB | nothing: runs alone |

Recorded lowest free memory while a model was loaded and generating (recorded in the
build notes, not by bench/):

- Qwen3.6 Q6_K_P alone: about 16 GB free
- Gemma alone: about 42 GB free
- Qwen4 Q4_K_M alone: 15.9 GiB free

How to pick a threshold: file size + KV cache at full context + a few GiB of margin for the
CUDA context and compute buffers, then check it against the lowest `MemAvailable` you see
during a long generation. The guard reads `/proc/meminfo` once, at start; it does not watch
memory afterwards, so the threshold has to cover the worst case.

Tips:
- `free -g` "available" and `/proc/meminfo` `MemAvailable` are the figures to watch. The
  page cache (buff/cache) is reclaimable and counts as available.
- A cold load reads the whole GGUF. If the file is still in the page cache from a recent
  run, the load is much faster; note which case you measured.
- Swap on NVMe exists here but is not a plan: a model paging to swap is unusably slow.
