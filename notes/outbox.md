---
title: Outbox Notes
status: active
kind: guidance
description: >
  Rules for outbox addressing enforcement (OX-08: one actor in `to`, refused
  at the seal, ADR-0232), the structure of
  `handle_outbox_item`, and the test coverage every delivery change carries.
related_specs:
  - specs/outbox.yaml
related_notes:
  - notes/outbox-delivery-reliability.md
  - notes/case-communication-model.md
  - notes/architecture-adapters.md
  - notes/wire-artifact-immutability.md
relevant_packages:
  - fastapi
  - vultron/adapters/driving/fastapi
  - vultron/adapters/outbox_sealed_body.py
---

# Outbox Notes

Delivery ordering, retry, and dead-lettering are in
[outbox-delivery-reliability](outbox-delivery-reliability.md).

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

---

## `handle_outbox_item` Orchestrates Named Helpers

`handle_outbox_item()`
(`vultron/adapters/driving/fastapi/outbox_handler/drain.py`) only sequences
named helpers (`_load_sealed_body`, `_validate_to_field`,
`_warn_secondary_addressing`, `_validate_inline_object` in `outbox_delivery.py`;
`_extract_recipients` in `outbox_addressing.py`). A new `OX-*` or `MV-*` outbox
requirement is a new `_<action>_<subject>` helper called from it, never inline logic, so
each protocol check stays independently reviewable and testable.

**A helper guards or refuses; it never repairs.** The handler is a dumb relay
(VM-08-003, OX-07-001): it delivers the body the emitting adapter sealed
(`vultron/adapters/outbox_sealed_body.py`) and reads nothing else. Expansion,
re-typing, or hydration helpers make the wire disagree with the ledger; do not add one.
See `notes/wire-artifact-immutability.md` § "How the blob reaches delivery".

---

## Every Delivery Change Carries Targeted Unit Tests

A change to recipient routing, the sealed-body relay, or activity validation in the
outbox handler MUST add or update the unit test for that behavior, because a delivery
regression is silent message loss (#653):

| Behavior | Tests |
|---|---|
| Recipient extraction and dedup | `test/adapters/driving/fastapi/test_outbox_helpers.py` |
| Sealed body reaches the emitter byte for byte; a missing sealed body is dropped with an ERROR | `test_outbox_handle_item_delivery.py`, `test_outbox_sealed_body_delivery.py` |
| `to:` refusal, secondary-addressing warning, inline-object integrity | `test_outbox_handle_item_validation.py` |

Multi-actor behavior is covered by the demo suites, not these unit tests. A change that
modifies an existing test says why in the commit message.
