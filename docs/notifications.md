# Notifications

Every message is classified into one kind, and a routes file decides what each kind does:

| Kind | Push | Email | Example |
|---|---|---|---|
| needs | yes | yes, batched 5 min | "a draft is ready for review" |
| failure | no | yes, from a reserve | "nightly backup failed on one target" |
| system | yes | no | "guard refused a model start" |
| result | no | daily digest | "batch finished, N rows kept" |
| silent | no | no | routine morning report |

- Push goes through ntfy. The topic name works like a password; keep it out of git and logs.
- Email has a daily cap (5) with 2 kept back for failures, so a noisy day can't use up the alert that matters.
- Repeated identical failures are suppressed for 6 hours.
- A systemd `OnFailure=` template unit turns any unit failure into a notification. Example: `configs/systemd/edge-onfailure@.service`.
