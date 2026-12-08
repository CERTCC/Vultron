---
source: NOTES-activitystreams-semantics--activities-are-state-change-notifications-not-commands
timestamp: '2026-12-08T18:59:42.728139+00:00'
title: Activities Are State-Change Notifications, Not Commands
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant with docs
**Superseded by:** docs/topics/message_semantics.md § Messages are announcements, not commands

---

## Activities Are State-Change Notifications, Not Commands

An Activity states that the sender **already** made a protocol-relevant
transition (RM, EM, or CS); it is not a remote procedure call. The receiver
treats it as an assertion about the sender's state, updates its own model of the
case (reports, participants, embargo, CS events), and then its own behavior logic
decides what to do next. Work outside the protocol (reproduction, fix
development, human negotiation) causes the Activity; the Activity never causes
the work.
