---
source: NOTES-as2-vocabulary-alignment--invites-use-the-specs-slots-and-the-stub-is-the-cases-preview
timestamp: '2026-12-08T18:56:15.805096+00:00'
title: Invites Use the Spec's Slots, and the Stub Is the Case's Preview
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — #6244 and #6498 closed; the section reported itself built
**Superseded by:** ADR-0205; SE-01-009; vultron/wire/as2/extractor/_instances.py; notes/stub-objects.md

---

## Invites Use the Spec's Slots, and the Stub Is the Case's Preview

Issue: #6244. Record: ADR-0205.

**Built (case Invites).** Both case Invites name the case in `object` and the
invitee in `target`: the stub Invite's object is the case's typed reference carrying
the stub as its `preview`, the full-case Invite's the whole case, and patterns tell
them apart by `object_form` (SE-01-009). The stub has no `caseId` and no `/stub` id.
See `vultron/wire/as2/extractor/_instances.py` and
[stub-objects.md](stub-objects.md).

**Built (embargo Invite).** `Invite(EmbargoEvent)[target=Actor]` names the invitee
in `target` as well as `to` (#6498).

**AS2 basis.** VOC Invite: object is the event, target the invitees ("Sally invited
John and Lisa to a party"); issue #619 confirms Invite is the one verb whose `target`
is the person, kept for compatibility.
