# IMPLTS-07-003 (retired)

- **Retired**: 2026-12-02 (#6853)
- **Replacement**: IMPLTS-07-002
- **Why**: mypy is removed; pyright is the project's only type checker, run on changed files locally and on the whole project in CI (ADR-0221, Epic #6849 planning 2026-12-02)
- **Last text**:

```yaml
  - id: IMPLTS-07-003
    priority: MUST
    kind: project
    verification_debt: '#2575'
    statement: The project MUST use mypy for static type checking.
    rationale: >-
      mypy is the reference type checker for the Python typing rules. It reports some
      errors that pyright does not, and pyright reports some that mypy does not, so the
      project runs both (IMPLTS-07-002).
```
