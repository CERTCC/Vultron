---
title: "The spec-lint check that refuses a directory-only verification line has no requirement of its own; it cites MS-10-009, a review-judgment rule"
type: learning
timestamp: "2026-12-08T23:30:00Z"
source: ISSUE-3612
signal: spec-gap
---

**Trigger.** You change or cite the spec-lint hard error for a `protocol` or
`foundation` `verification:` line that names a test directory and no test
module (`check_directory_only_clauses` in
`vultron/metadata/specs/verification_refs.py`, added for #7097 and #7178).

**Gap.** No requirement states this check. It cites MS-10-009, whose
verification is a reviewer's judgment, and MS-10-009's line now names the check
as one automated part. The neighbouring mechanical checks each have their own
requirement: MS-10-010 for a named test that must exist, and MS-10-011 and
MS-10-027 for a named file that must carry the marker. Without one, nothing
states which kinds the check holds (both implementer kinds today), and nothing
states that a test module counts before it exists, so that a spec written
before its test passes.

**Evidence.** PR #7182. The brief limited that PR's spec edits to
`verification:` lines, so no requirement was added there.

**How to apply.** `learn` should add an MS-10 requirement next to MS-10-010,
for example: "spec-lint MUST report as a hard error each `protocol` or
`foundation` `verification:` clause that names a test directory and no test
module." Then point MS-10-009's verification line at it.

**Promoted**: 2026-12-11 — new MS-10-043 states the check; MS-10-009's verification points at it.
Docs PR: https://github.com/CERTCC/Vultron/pull/7336.
