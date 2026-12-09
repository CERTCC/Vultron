---
title: "The blackboard key-naming rules prescribe the id slicing that MV-05-002 forbids"
type: learning
timestamp: "2026-12-09T00:00:00Z"
source: ISSUE-7054
signal: spec-contradiction
---

**Trigger.** You build or rename a blackboard key from an object id, such as a
per-recommendation or per-answer handoff key, or the `object_<id>` keys of the
`ReadObject` and `UpdateObject` helpers. Or you work the strict xfail in
`test/architecture/test_core_treats_object_ids_as_opaque.py`.

**Question for `learn`.** Which rule wins for keys? MV-05-002 (protocol, MUST)
says core treats object ids as opaque URIs. BTND-03-004 and BTND-03-008
(project, MUST) say a key's id part *is* the id's last `/` segment, or its last
`:` segment for a URN. OID-03-001's rationale and `notes/bt-pitfalls.md`
§ "Namespaced Inter-Node Handoff Keys" give the same means. Two ids that share
a last segment then share a key. An example is two concurrent `Offer`s from
different hosts whose ids both end in `/1`.

**Evidence.** #7054 removed every other id-slicing site in core. The four key
sites stay in the strict xfail, because changing them breaks BTND-03-004 and
BTND-03-008 as written, so the choice was put to the maintainer on the
issue, #7054.

**How to apply.** The recommended resolution is to key each slot on a hash of
the whole id (`derived_object_id`). That key holds no `/` (BTND-03-005) and is
not the raw URI (OID-03-001). Then amend BTND-03-004, BTND-03-008 and
OID-03-001's rationale to say so, and update the two notes. Until the
maintainer rules, do not add a new key built from an id's last segment, and do
not change the existing four.
