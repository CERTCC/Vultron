---
title: "MV-05-001 does not say which fields are reference fields, or which edges check them"
type: learning
timestamp: "2026-12-09T00:00:00Z"
source: ISSUE-7052
signal: spec-ambiguity
---

**Trigger.** You change what the parse edge or the fetch edge refuses for an
`id` or a reference, and you read MV-05-001 to decide which fields it covers.

**Claim.** MV-05-001 says "ID and reference fields" with no list and no edge.
Issue #7052 named 12 activity fields; the fix also checks every AS2 property whose
range is an object or a link (`instrument`, `result`, `audience`, `generator`,
`tag`, `location`, `attachment`, `icon`, `image`, `url`, `replies`) and a
Link's `href`, at the parse edge and the fetch edge. Both widenings were
queued for the maintainer because the requirement does not decide them.

**Evidence.** `vultron/wire/as2/reference_uris.py` (`reference_keys()`);
the AC-1 field list of #7052; the queued items in the #7052 PR body.

**Corroboration to look for.** A later change to the key set, or a Vultron
extension property that holds an id (such as a case's participant list), with
no rule to say whether it is a reference field.

**Promoted**: 2026-12-11 — MV-05-001 now names the ActivityStreams reference fields, on received and fetched bodies, with the public collection's spellings read as its URI.
Docs PR: https://github.com/CERTCC/Vultron/pull/7336.
