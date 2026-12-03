---
source: ISSUE-6727-malloc-arenas
timestamp: '2026-12-02T21:25:35.753967+00:00'
title: Cap test processes' malloc arenas
type: implementation
---

Issue #6727 (reopened). PR: https://github.com/CERTCC/Vultron/pull/6875

Symptom: after #6793 released every tree run's blackboard clients, an
in-process demo worker still died (`node down: Not properly terminated`) in
large loaded local gates, three times on 2026-12-02.

Root cause: glibc malloc arenas. Each busy thread gets an arena, and freed
pages stay in it. In-process demo deliveries run on short-lived threads, so
the worker grew by tens of MiB per test with live objects flat:
test_pcr_late_joiner.py grew 127 MB over 4 tests (7 MB with malloc_trim
after each test, 4 MB with arenas capped).

Fix: test/support/malloc_arenas.py caps the arenas at 2 via mallopt from the
root conftest's pytest_configure, in every test process. The rv module's
peak budget drops from 210 to 160 MiB. Notes and the run-tests how-to
describe it.
