---
source: NOTES-outbox--addressing-is-one-actor-in-to-ox-08
timestamp: '2026-12-08T18:58:38.457817+00:00'
title: Addressing Is One Actor in `to:` (OX-08)
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — every statement is an OX-08 requirement (the empty-to split follows from OX-08-003 and OX-08-008)
**Superseded by:** OX-08-001 to OX-08-008; ADR-0232; root AGENTS.md row 'Who sends what to whom'

---

## Addressing Is One Actor in `to:` (OX-08)

Every outbound Vultron activity is a direct message to one actor: `to:` names exactly
one actor, never a collection, and `cc`/`bto`/`bcc`/`audience` stay empty (OX-08-005,
OX-08-006, ADR-0232). A message for several actors is one activity to each, under an
id derived from the act and the recipient, built by `_EmitToEachRecipientBase` in
`vultron/core/behaviors/helpers/emit.py` (OX-08-007). `seal_outbound_body` raises
`VultronOutboundAddressingError` on any other addressing, before signing or storing,
so the check covers every sender (OX-08-008).

The seal does not refuse an empty `to:`; delivery does. `handle_outbox_item` refuses
it with `VultronOutboxToFieldMissingError` (OX-08-001/002; an empty list is as bad
as `None`). Its WARNING on `cc`/`bto`/`bcc` (OX-08-004, ADR-0109) is a backstop for a
body that skipped the seal.
