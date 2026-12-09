---
source: NOTES-as2-vocabulary-alignment--every-vultron-property-has-a-json-ld-term
timestamp: '2026-12-08T18:56:18.982375+00:00'
title: Every Vultron Property Has a JSON-LD Term
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered and redundant — #6253, #6407, #6408, #6409, #6422 and #6417 closed
**Superseded by:** ADR-0194; VM-10-007 to VM-10-013; ARCH-18-012; vultron/metadata/wire_context/terms.py; notes/vocabulary-registry.md § 4a

---

## Every Vultron Property Has a JSON-LD Term

Issue: #6253. Decision record: ADR-0194. Requirements: VM-10-007 to VM-10-013,
ARCH-18-012.

**Decision.**

1. **Declared, never inferred.** Every Vultron wire field carries the property
   marker (`vultron_property(definition, kind)`) with a one-line definition and a
   value kind. A field without it must be a term that a cited context defines: AS2,
   data-integrity v2, Multikey v1, or Controlled Identifiers v1. A test fails on a
   field that is neither. Nested models count; `exclude=True` fields do not.
2. **Typed as AS2 types its own.** IRI value → `"@type": "@id"`; a verbatim
   received document (`payloadSnapshot`) → `"@type": "@json"`; an ordered array →
   `"@container": "@list"`; an IRI-keyed map (`actorParticipantIndex`,
   `pendingEmbargoProposalIndex`) → `"@container": "@index"`, so its keys are not
   read as properties. The maps stay on the wire: a case's participants may arrive
   as bare ids, so a receiver cannot rebuild them.
3. **One meaning per name.** Two declarations of one wire name carry the same
   definition and kind. A Vultron term never reuses an external term's name. A name
   with two meanings is renamed apart; type-scoped terms are not used.
4. **External terms from pinned copies.** The four contexts are copied byte for
   byte under `third_party/jsonld/` with a pin record (URL, SHA-256), as
   `third_party/csaf/` is. No watch job: the versioned contexts never change at
   their URLs and AS2 changes rarely and only by addition.
5. **Pending fixes are owned ratchets.** The check lands first. Each field it would
   refuse today, or that the review found duplicates an AS2 term, sits in a ratchet
   constant per owner Task (`# owner: #N`), never one shared list, and never an Idea
   as owner: `plan-issue` closes an Idea at planning, long before the field changes.
   ARCH-18-012 refuses a PR that closes an owner its ratchet still cites.

**AS2 basis.** CORE extensibility: extension terms are defined in a JSON-LD context;
the AS2 context maps unknown terms to blank nodes (`"@vocab": "_:"`). Signing is not
the risk: `eddsa-jcs-2022` signs the JSON text and expands nothing.

**Today.** Every field this review leaves a Vultron term carries the marker, and
`docs/ns/context.jsonld` maps each one, typed by its value kind; the generator
(`vultron/metadata/wire_context/sync.py`) walks the nested models too. The term
check (`vultron/metadata/wire_context/terms.py`, run by `uv run wire-context
--check` and the unit suite) refuses a field with no term, a Vultron property named
like a pinned external term, and two disagreeing declarations of one name. An
external term counts only when a context in `CITED_CONTEXTS` defines it: AS2,
data-integrity v2, Multikey v1 and CID v1. The actor profile cites Multikey v1 and
CID v1 after its own contexts (`PROFILE_KEY_CONTEXTS` in
`vultron/wire/as2/signing.py`), so `Multikey` and `assertionMethod` resolve in a
JSON-LD processor. Each field the check
refuses today is an entry in its owner's ratchet in
`test/metadata/wire_term_ratchets.py`. An unmarked field named like a marked one
resolves to the marked one's meaning, so the check reports it as having no term.
The check walks computed fields too, so the case's derived `activeParticipants` is
marked.

**Field review.** Every field the review found has been fixed by its Task, so no
row and no ratchet entry is left. A ratchet entry holds a field only when a rule
refuses it. A field that reuses an AS2 term with another
meaning breaks no rule, so only this review finds it: CSAF's free-text note
`audience` travels as `intendedAudience`, not AS2 `audience` (CM-05-018). An Offer
and an Invite carry the roles they propose in one field, `roles`, declared on
`as_Offer` and inherited by `as_Invite` (#6417).

Every other field is a Vultron term. `state`, `status` and `kind` are each used once
on the wire, and `caseStatus` is declared once, on a participant status, so none of
them is a clash.

**Touches.** VM-10, ARCH-18, CM-05-018, CSAF-03-008, EP-01-002, EP-01-003,
EP-01-005, CLP-14-012, ADR-0194, `notes/vocabulary-registry.md` § 4a, the context
generator, `third_party/README.md`.
