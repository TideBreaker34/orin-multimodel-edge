# Qwen4 / Qwen3.6 / Gemma 4 + ComfyUI on one Jetson AGX Orin 64GB at 50W

Configs, start guard and benchmarks from running three llama.cpp model servers on a single Jetson AGX Orin 64 GB developer kit, next to an image-generation stack (ComfyUI) that shares the same GPU, unattended, on a schedule.

Everything here comes from configs that run on the box, or from numbers measured on it. Numbers that were not measured are marked as such. The example configs in `configs/` are sanitized copies of the real ones; the paths are generic.

---

## The box

| | |
|---|---|
| Board | Jetson AGX Orin Developer Kit, 64 GB unified memory (62,828 MB visible to Linux) |
| Software | L4T R36.5.0 (JetPack 6.x line), kernel 5.15.185-tegra, CUDA 12.6 |
| Power mode | `MODE_50W` (`nvpmodel -q`). The board stays at 50 W because of the site's power budget; every number below is at 50 W |
| Inference | llama.cpp `llama-server`. Two builds: commit `8e53fcefd` (Aug 2026) for Qwen3.6 and Gemma, and `6a7b0a0` (b13133, Dec 2026) for Qwen4, which the older build cannot load (`unknown pre-tokenizer type: 'qwen4'`) |
| Co-tenant | ComfyUI on the same GPU and the same memory |

## The models

| Unit | Port | Model | File | Context | Slots | Job |
|---|---|---|---|---|---|---|
| `edge-qwen` | 11520 | A community fine-tune of Qwen3.6-35B-A3B, Q6_K_P | 30.6 GB | 131,072 | 1 | agent / coding model |
| `edge-gemma` | 11521 | Gemma 4 12B it, QAT q4_0 | 7.0 GB | 65,536 | 1 | coordinator and judge |
| `edge-qwen4` | 11522 | Qwen4-35B-A3B, Q4_K_M | 37.3 GB | 32,768 | 4 | batch generator; runs **alone** |

Shared flags: all layers on the GPU (`--gpu-layers all`), `--flash-attn on`, KV cache quantized to `q8_0` for both K and V (`LLAMA_ARG_CACHE_TYPE_K/V`), `--jinja`, bound to `127.0.0.1`, `Restart=no`. Full units: [`configs/systemd/`](configs/systemd/).

Licences (from GGUF metadata where present): Qwen4-35B-A3B `apache-2.0`; Gemma 4 12B `apache-2.0`. Check the licence of any fine-tune you use separately; its metadata may not carry one.

## Measured numbers

All at `MODE_50W`, one model loaded at a time, ComfyUI idle. Method and raw logs: [`bench/`](bench/).

**Measured on Dec 9, 2026 (bench/, this repo).** Qwen4-35B-A3B Q4_K_M, loaded alone, reasoning off, 493-token prompt, 256 generated tokens, 3 runs each:

| Metric | Result |
|---|---|
| Prompt processing | 391–397 tok/s (mean 393) |
| Generation, single stream | 25.78–25.84 tok/s (mean 25.8) |
| Generation, 4 parallel requests (`--parallel 4`) | 45.3–45.7 tok/s aggregate (about 14.2 tok/s per stream) |
| Cold load (`systemctl start` → `/health` 200, guard included) | 42.1 s (one run; file probably partly in page cache) |
| Stop | 4.7 s |
| RAM used, generating (tegrastats) | 42.8 GB single stream, 44.5 GB peak with 4 parallel (of 62.8 GB); 14.0 GB with no model |
| Module power, rail sum (VDD_GPU_SOC + VDD_CPU_CV + VIN_SYS_5V0) | 9.6 W idle without a model · 25.3 W mean single stream · 27.5 W mean, 30.0 W peak with 4 parallel |

At 50 W, four parallel slots give about 1.8× the single-stream throughput for about 2 W more.

**Recorded earlier on the same board** (build notes, Dec 2026; one model at a time; not re-measured by `bench/`):

| Model | Generation tok/s | Prompt tok/s | Lowest free RAM while loaded |
|---|---|---|---|
| Qwen3.6-35B-A3B fine-tune, Q6_K_P | 23.2 | 323 | about 16 GB |
| Gemma 4 12B QAT q4_0 | 14.0 | 344 | about 42 GB |
| Qwen4-35B-A3B Q4_K_M (first run after the build) | 25.7 | 355 | 15.9 GiB |

**Not measured:** a Qwen3.6 or Gemma rerun with `bench/` and the swap time between models (Qwen4 → Gemma), because those two models are scheduled only inside their daytime window and weren't started outside it. Power is the module's own rail sum, not measured at the wall.

## Lessons

### 1. Budget 64 GB of unified memory like a shared bank account

On Orin the CPU and the GPU draw from the same RAM. Model weights, the KV cache, ComfyUI, the desktop, your Python and the page cache all compete for the same bytes, and there is no separate VRAM figure to watch. The only number that matters at start time is `MemAvailable`.

What works here:
- **Weights + KV + margin, per model, written down.** The start guard has a per-model minimum free-memory threshold: 34 GiB for the 30.6 GB Qwen3.6, 10 GiB for the 7 GB Gemma, 41 GiB for the 37.3 GB Qwen4. If `MemAvailable` is below it, the model does not start.
- **Quantize the KV cache.** `q8_0` K and V roughly halve the KV cache compared with f16. That is what lets a 131k context fit beside 30 GB of weights.
- **Know which pairs fit.** Qwen3.6 (30.6 GB) + Gemma (7 GB) fit together. Qwen4 (37.3 GB) does not fit with anything else, so it runs alone (see lesson 3).

### 2. Load models by direct path, not through a shared symlink

At one point the agent model was loaded through a chain of symlinks (`active.gguf` → `selected.gguf` → the real file), and another tool on the same machine could repoint that chain and rewrite the unit's `--model` line. A server could then come up with a different model than the one you tested, with nothing in its own config showing it.

The fix: each unit names its model file by **direct path**, each unit owns its own port, and only the guard decides whether it may start. If you want to switch models, edit the unit and keep the change visible in version control.

### 3. Alternate models that don't fit together

Qwen4 (37.3 GB at Q4_K_M) plus anything else would leave too little memory. Instead of squeezing, the batch job alternates:

1. stop the agent models;
2. start Qwen4 alone and generate with 4 parallel slots;
3. stop Qwen4;
4. start Gemma alone and judge the output;
5. stop Gemma.

The guard enforces it: Qwen4 refuses to start while Qwen3.6 or Gemma is up, and they refuse while Qwen4 is up. The swap costs one cold load each way (see the table), which is cheap next to an hour-long batch.

### 4. The GPU co-tenant: ComfyUI and the start guard

A diffusion job and a 30 GB LLM cannot share 64 GB of unified memory safely; the loser is whichever process allocates last, and with unified memory an out-of-memory event hits everything on the box, not one card. So **the image stack has priority, always**:

- Every model unit has `ExecStartPre=` [`model-guard`](configs/model-guard.py). It refuses to start if ComfyUI has a running or queued job (it reads `http://127.0.0.1:8188/queue`), if the queue is unreadable (fail closed), if an exclusive model is up, if another model server holds a known port, or if `MemAvailable` is under the model's threshold. Every refusal is written to the systemd journal and a small JSON status file; none is silent.
- While the agent models run, a watcher thread polls the ComfyUI queue every 5 seconds. When a job appears, it stops the current agent cycle and unloads both models. It waits for ComfyUI to be idle for a settle period before loading them again.
- No `Restart=` on model units: a model that died should not come back by itself into a machine that may be busy with something else.

What happened: on Dec 9, 2026, at 4:32–4:33 PM, Qwen3.6, Gemma and a ComfyUI image job ran at the same time and used more than the board's memory. The kernel's out-of-memory killer killed a desktop app twice and then the Qwen server, which held 31.7 GB at the time. The start guard was added about 20 minutes later, and the ComfyUI watcher later that day.

### 5. Turn reasoning off for batch generation

Qwen4 and Gemma 4 think by default. With a fixed token budget, they spent all of it on hidden reasoning and returned **empty content**. For structured batch output, send:

```json
"chat_template_kwargs": {"enable_thinking": false}
```

with every request. Keep reasoning on for the interactive agent model if you like; turn it off wherever you parse the output.

### 6. 50 W is a real constraint, and it is enough

The board runs at `MODE_50W`, not MAXN, because the site's power budget comes first. The tuning happens in software instead: quant choice, KV quantization, context length, parallel slots, and never running two big models at once. Measured board power during generation is in the table above. A mixture-of-experts model (35B total, about 3B active) is what makes 20+ tok/s possible at this power.

### 7. One scheduling loop, with windows that leave open GPU time

All GPU work lives in one timetable file, one line per window, in local time:

```json
{
  "agent_work":        "09:00-17:00",
  "batch_generation":  "01:00-04:00",
  "reserved_future":   "04:00-07:00",
  "reserved_enabled":  false
}
```

- The windows must not overlap; the loader rejects a file where they do.
- Whatever is **not** in a window is open GPU time for the owner (here 17:00–01:00 and 07:00–09:00). Don't schedule all 24 hours.
- 30 minutes before a window ends, no new work starts; at the end, models unload.
- A batch job that would have under 60 minutes left doesn't start.
- The agent loop and the batch job exclude each other in both directions.

One loop and one file is easier to reason about than several cron jobs that each believe they own the GPU.

### 8. External actions happen only on a human press

The models draft; a person publishes. Anything that leaves the machine (a post, a submission, a publish, a payment) waits on a card for a human to press. Each press is written to an append-only JSON Lines journal, **hash-chained**: every record carries `prev`, the SHA-256 of the previous raw line, starting from `"genesis"`. Editing or deleting an old line breaks every later link, and the verifier reports where.

```python
prev = "genesis"
for line in journal_lines:
    rec = json.loads(line)
    assert rec["prev"] == prev, "chain broken here"
    prev = hashlib.sha256(line.encode()).hexdigest()
```

### 9. Notifications: push only for what needs a human

- Push (ntfy) is reserved for "something needs you" and for system problems. Routine results are not pushed; they go into a daily digest.
- Email for "needs you" items is batched (5-minute window) so a burst becomes one email, and nothing is dropped.
- A daily email cap, with a reserve kept for failures, so a noisy day can't hide the alert that matters.
- A systemd `OnFailure=` hook on the model and service units sends the failure alert (example template: [`configs/systemd/edge-onfailure@.service`](configs/systemd/edge-onfailure@.service)).
- Treat the ntfy topic as a password: anyone who knows it can read and post to it.

### 10. Nightly git backups that can't leak credentials

A nightly job snapshots each source tree into its own private git remote. The pipeline is:

1. **Prepare.** Read the source read-only. Drop credential-shaped files by name (`.env*`, `*.key`, `*.p12`/`*.pfx`, SSH keys, `.netrc`, `.git-credentials`, …), scan contents for secret-shaped values, and enforce a 100 MB file limit. Write a manifest of what was included and excluded.
2. **Validate.** The candidate commit must be a fast-forward, must not delete existing paths, must pass a verification pass, and the remote must not have moved meanwhile.
3. **Push** atomically, never `--force`.
4. **Verify** independently with `ls-remote`, then promote.

A target that fails any gate is skipped (fail closed), and the others still run. The result is logged and pushed as a notification.

### 11. Quality gates for generated data

Every generated row must pass all gates. Failures are dropped, never patched by hand.

1. **Schema:** valid JSON with every required field.
2. **Deterministic fact check:** parse the text and check each number and name against the source row. This gate exists because a model wrote a slot number as "240,000,1234". The judge alone is not trusted with facts.
3. **Verification:** code compiles and its tests fail before the fix and pass after; on-chain rows match the parsed transaction.
4. **Judge:** a second model scores per criterion. It can reject but never overrides gates 2–3.
5. **Planted controls:** ten known-bad rows are mixed blind into each judging batch. If the gates don't catch them, the judge isn't working.
6. **Dedup:** normalized hash plus n-gram overlap removes near-duplicates.
7. **A human spot check** of 20 rows before the first release of anything.

---

More detail: [`docs/`](docs/). Licences: code under [MIT](LICENSE), write-up under [CC BY 4.0](LICENSE-docs).
