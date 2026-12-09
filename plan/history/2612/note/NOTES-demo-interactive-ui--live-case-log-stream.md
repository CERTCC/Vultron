---
source: NOTES-demo-interactive-ui--live-case-log-stream
timestamp: '2026-12-08T19:02:45.093699+00:00'
title: Live case log stream
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — the stream is built (#3641, closed) and documented for readers
**Superseded by:** vultron/adapters/driving/fastapi/ledger_stream.py; docs/tutorials/container_demos.md (ledger stream paragraph); TRIG-09, SYNC-02-001

---

### Live case log stream

The stream is built (#3641): `GET
/api/v2/actors/{actor_id}/demo/cases/{case_id}/log/stream`, prototype-only
(TRIG-09), in
`vultron/adapters/driving/fastapi/routers/demo_triggers/ledger.py` and
`vultron/adapters/driving/fastapi/ledger_stream.py`. Each event's `id:` is the
entry's `log_index`, `?since=` or `Last-Event-ID` resumes, a quiet stream
sends a `: keepalive` comment so a client reading with a timeout keeps its
connection (#6531), and the stream is demo tooling, not a replication channel
(SYNC-02-001).
