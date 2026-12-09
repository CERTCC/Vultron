---
source: NOTES-selective-disclosure--redaction-builds-a-preview
timestamp: '2026-12-08T19:01:10.957123+00:00'
title: Redaction Builds a Preview (selective-disclosure)
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered and redundant — #4568, #5743, #6511 closed; marker at vultron/core/models/redacted.py; reads_as_typed_reference excludes Redacted
**Superseded by:** MV-12-001..006, MV-10-001, MV-10-002, ADR-0193; the not-anonymity, not-CM-09 and previews-only points stay in notes/selective-disclosure.md § What a Redaction Is, and Is Not

---

## Redaction Builds a Preview (#4568, ADR-0193)

A field can be absent (unknown or not applicable), `null` (no value), or
**redacted**: it has a value the sender withholds from this recipient. Only a
preview can say the last one. A preview is a limited view of an object for a
recipient not yet entitled to it, never the object itself. The case stub is the
first, and is the case's AS2 `preview` (ADR-0205); wider previews (report,
reserved vul record, draft advisory) are #6257.

- **Wire form** (MV-12-003): `{"type": "Redacted", "summary": "<reason>"}`,
  `summary` optional, no other field, never the withheld value. `Redacted` is
  declared as a Vultron extension term under the rule #5743 writes.
- **Previews only** (MV-12-002): a receiver refuses a marker outside a
  preview. A full object never holds one, so no domain field widens to "value or
  marker" and a stored case never carries one. Withholding one field of an
  otherwise full object is not supported: the shared, hash-chained ledger would
  hide it from the whole case anyway.
- **Not anonymity.** Hiding a participant's identity (#2562) gives the others a
  working stand-in, an alias a Coordinator relays through, held in the shared
  case for good. A redaction is a visible gap, usually lifted on admission, and
  a redacted identity cannot be addressed.
- **Not CM-09's redacted case view.** `RedactedVulnerabilityCase` (CM-09-001)
  is a planned production type: a whole, separate case object for an invitee.
  A preview marker withholds single fields of a limited view; neither replaces
  the other.

The marker type is `vultron/core/models/redacted.py`, registered in
`WIRE_TYPE_MAP`, and refuses every field but `type` and `summary`.
`reads_as_typed_reference` excludes `Redacted`, so a marker of only `id` and
`type` is a marker, never a reference.

**A receiver reads a preview as sent** (MV-12-001, MV-12-006): a marker anywhere
inside it, at any depth, and each nested object as far as the sender showed it.
It decides on the invitation, not on the preview's shape, so it does not refuse
a cut-down nested object. It still refuses a marker outside a preview, a
preview out of place (MV-10-002), and a case preview without its own `id`,
`type` or `summary` (MV-10-001). The walk in
`vultron/wire/as2/case_reference_placement.py` stops at a preview, so it meets
a marker only outside one.
