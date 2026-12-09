---
source: NOTES-actor-knowledge-model--akm-05-the-seam-lives-in-prepare
timestamp: '2026-12-08T19:00:40.748735+00:00'
title: 'AKM-05: Actor Addressing and Resolution (bullet: The seam lives in the use
  case''s _prepare(), not a BT node)'
type: note
---

**Archived:** 2026-12-08
**Reason:** stale: delivered — peer resolution is now the create_peer_record_tree subtree composed into every peer-naming trigger's tree, which the section's ResolveActorDetails bullet already states
**Superseded by:** vultron/core/behaviors/actor_resolution_tree.py; vultron/core/use_cases/triggers/actor/_peers.py; ADR-0207; AKM-05-002

---

- **The seam lives in the use case's `_prepare()`, not a BT node.** Recording a
  peer changes no protocol-observable state, so BT-15-001 does not apply. The
  backend still runs as a one-tick tree through `BTBridge`, acting as the acting
  actor, so its ports are wired (#2707). Promote it to a BT
  subtree only if a real directory service needs async or blackboard
  interaction; the ADR-0025 bundle factory already supports that without
  changing call sites.
