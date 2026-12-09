---
source: NOTES-event-driven-control-flow--anti-pattern-the-demo-does-the-cascade
timestamp: '2026-12-08T18:58:38.903373+00:00'
title: 'Anti-Pattern: the demo does the cascade'
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — EDF-05-001/002/005, DEMOMA-05-001/002/005, vultron/demo/AGENTS.md; the pointer moved to the note intro
**Superseded by:** EDF-05, DEMOMA-05, vultron/demo/AGENTS.md

---

## Anti-Pattern: the demo does the cascade

```python
# WRONG: the demo performs steps the actor's tree should cascade into
post_to_trigger(client, vendor_id, "validate-report", body=report_params)
post_to_trigger(client, vendor_id, "create-case", body=case_params)

# RIGHT: trigger the primary event, then observe the settled state
post_to_trigger(client, vendor_id, "validate-report", body=report_params)
wait_for_case_on_container(...)
```

A scenario demo drives actors only through trigger endpoints and never posts to
another actor's inbox; see `vultron/demo/AGENTS.md` § "Puppeteer Actors via
Trigger Endpoints, Never Spoof via Inbox Injection". The cascade-after-the-tree
anti-pattern inside a use case is in `notes/use-case-behavior-trees.md`.
