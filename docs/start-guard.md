# The start guard

`configs/model-guard.py` runs as `ExecStartPre=` of every model unit. Exit 0 lets systemd
start the server; exit 1 refuses, prints the reason to the systemd journal, and writes
`var/models/guard-last.json` so a dashboard can show it.

It refuses when any of these is true:

1. Another model server you list (`EXTERNAL_UNITS`) is active, or something listens on a
   port in `EXTERNAL_PORTS`.
2. An exclusive partner is up (`EXCLUSIVE`): the big batch model runs alone.
3. ComfyUI has a running or queued job, or its queue answers with something unreadable
   (fail closed). ComfyUI not running at all counts as idle.
4. `MemAvailable` is below the model's threshold (`MIN_FREE_GIB`).
5. The guard itself throws: any exception is a refusal.

Because it sits in the unit, it applies no matter who starts the model: a scheduler, a
dashboard button, or a person typing `systemctl --user start`.

What it does not do: it does not watch the model after start. A separate watcher stops the
agent models when a ComfyUI job appears (see scheduling.md).
