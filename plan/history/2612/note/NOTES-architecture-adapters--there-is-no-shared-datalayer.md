---
source: NOTES-architecture-adapters--there-is-no-shared-datalayer
timestamp: '2026-12-08T18:57:15.650528+00:00'
title: There is no shared DataLayer
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant; the store-file layout line is kept in the parent section's lead
**Superseded by:** DL-07-001/002/008/015/016/017/018/022, DL-07-011 to DL-07-014, ADR-0073

---

### There is no shared DataLayer

Per-actor storage is the layout, not a per-query filter (ADR-0073). Every
`SqliteDataLayer` belongs to exactly one actor and `actor_id` is a required
keyword (DL-07-002). One actor's writes cannot change what another reads,
including writes to the same object ID — two actors may each hold their own
replica of it (DL-07-001).

Practically: each actor gets its own SQLite file, named by
`actor_slug(actor_id)`, and its inbox/outbox queues live in that file rather than
being keyed by an `actor_id` column. There is no unscoped or "admin" mode to fall
back to, so a node-wide view must fan out over stores explicitly —
`hosted_actor_ids()` enumerates them. Enumerate from the node's own deployment and
base URL, never the process-wide store cache: in-process nodes share that cache, so
reading it lists, and then opens, other nodes' actors (DL-07-011 to DL-07-014).
