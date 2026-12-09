---
source: NOTES-activity-factories--design-rules
timestamp: '2026-12-08T18:58:39.064124+00:00'
title: Design Rules
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant; the reply-embedding and DeferredBuild bullets moved to vultron/wire/as2/factories/AGENTS.md
**Superseded by:** AF-01-002, AF-04-001, AF-04-003, AF-05-001, AF-05-003, ARCH-20-007; vultron/wire/as2/factories/AGENTS.md (Core Rule, Error Handling, Authored at the Act's Instant, Internal Classes Defer Their Build, Import Rules)

---

## Design Rules

- **Factories return the plain AS2 base type** (`as_Offer`, not
  `_RmSubmitReportActivity`). Callers need not know Vultron's inheritance
  hierarchy.
- **Internal activity classes stay private** (leading underscore) in
  `vocab/activities/`, imported only by `factories/`. They give Pydantic runtime
  validation for free; `test/architecture/test_activity_factory_imports.py`
  enforces the boundary.
- **Build through `build_activity`** (`factories/_construct.py`), never a
  per-factory `try/except ValidationError`: one place logs and raises
  `VultronActivityConstructionError` with the cause chained, so internal class
  names stay out of public errors (AF-04-001, AF-04-003, CS-22-001). Pass the
  fields as a callable, so an argument that refuses on purpose (`_named_case`,
  `as_answered`) is reported the same way; `test_construct.py` refuses a new
  handler.
- **The act's instant is a required `at`**: every factory, and every port
  method that builds an activity, takes it, and `build_activity` alone writes it
  as `published` and `updated`, so the signer's `authored_time` always has one
  (ADR-0176). A reply embeds the activity it answers as received
  (`read_received_as_received` + `as_answered`, DL-06-004), never a rebuild:
  a rebuild cannot carry the sender's `published`, which CLP-15-011 requires.
- **Every internal activity class carries `DeferredBuild`**
  (`vocab/activities/base.py`), listed or inherited, so its schema compiles on
  first use: each copies much of the nested vocabulary, and built at import
  they cost every process about 400 MiB (#6958). Nothing the app imports may
  build an activity at import, so its routers import example modules, never
  the `vocab_examples` aggregate, whose `sync` chain does.
  `test_activities_defer_build.py` checks both.
- **Factories build from primitives**, never from a dump of a domain object.
- **Tests import from `vultron.wire.as2.factories`**, as all external code does.
  Examples: `test/wire/as2/factories/`.
