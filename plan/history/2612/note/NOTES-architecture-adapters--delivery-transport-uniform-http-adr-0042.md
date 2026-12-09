---
source: NOTES-architecture-adapters--delivery-transport-uniform-http-adr-0042
timestamp: '2026-12-08T18:57:14.680662+00:00'
title: 'Delivery Transport: Uniform HTTP (ADR-0042)'
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant
**Superseded by:** OX-12-001/002/003/005/006/009/010, ADR-0042; the no-self-copy rule is CLP-10-001's rationale and ADR-0109

---

## Delivery Transport: Uniform HTTP (ADR-0042)

All inter-actor activity delivery goes over the REST inbox/outbox HTTP API: an
HTTP POST to the `inbox` the sender's held profile of the recipient names, or to
`{actor}/inbox/` only when it holds none (OX-12-009, OX-12-010). **Actors are
treated as if every recipient were remote** — there is no in-process shortcut for
co-located actors. This keeps co-located and remote delivery on one code path, so demos
faithfully model autonomous peers and inter-actor delivery bugs surface
in-process instead of being masked (ADR-0042, `outbox.yaml` OX-12).

- The production default `ActivityEmitter` is the HTTP delivery adapter.
- An activity whose recipient is the sender's own inbox (a participant-role
  activity addressed to a CASE_MANAGER that is the same actor, CLP-10-001) is
  delivered over **HTTP loopback**, using the same path as any other recipient.
  The CASE_MANAGER never mails itself a `cc:` copy of its own emission: the
  emitting tree commits the ledger entry (ADR-0109).
- **Application code MUST NOT construct `httpx.ASGITransport` directly**
  (OX-12-003). The only permitted use is FastAPI's `TestClient`, which uses
  `ASGITransport` internally to drive a single app's own endpoints.
- Do not reintroduce an in-process delivery shortcut for co-located actors;
  ADR-0042 removed it.

