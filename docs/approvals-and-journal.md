# Human-press approvals and the hash-chained journal

Rule: models may draft anything; nothing leaves the machine without a person pressing a
button (dashboard or phone). Agents have no credentials for posting.

Each press appends one JSON line to a journal. Each record has a `prev` field holding the
SHA-256 hex digest of the previous raw line; the first record uses `"genesis"`.
Verification walks the file, recomputes the digest of each raw line and compares it with
the next record's `prev`. A rewritten, inserted or deleted line breaks the chain at that
point.

Records hold who pressed (dashboard or phone), what was approved, and when. They do not
hold secrets.

This doesn't stop someone with write access from rewriting the whole file and recomputing
the chain. For that, keep the latest digest somewhere else as well, for example in the
nightly backup's commit.
