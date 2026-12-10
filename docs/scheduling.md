# One scheduling loop

- One JSON file holds every GPU window, one line each, local time, `HH:MM-HH:MM`.
  Windows may cross midnight. The loader refuses overlapping windows.
- Time outside every window is open GPU time for the owner. Leave some.
- Agent window: one tick per worker loop decides `off`, `wind-down` (last 30 minutes, no new
  cycles), or `on`. Off means: stop the running cycle, unload the models, set a pause marker
  that says who paused it. The loop only lifts a pause it set itself, so a pause a human set
  stays until the human lifts it.
- ComfyUI step-aside: a watcher thread polls the queue every 5 s while the agent models run.
  A job stops the cycle and unloads the models; they come back after ComfyUI has been idle
  for a settle period.
- Batch window: the nightly job checks its preconditions, refuses to start with under
  60 minutes left, alternates models (generator alone, then judge alone), and stops both
  at the end.
- The agent loop and the batch job exclude each other in both directions.
- Changes to the timetable take effect within a minute; no restart.
