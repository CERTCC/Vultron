# IMPLTS-07-012 (retired)

- **Retired**: 2026-12-02 (#6853)
- **Replacement**: IMPLTS-07-002
- **Why**: mypy is removed; pyright is the project's only type checker, run on changed files locally and on the whole project in CI (ADR-0221, Epic #6849 planning 2026-12-02)
- **Last text**:

```yaml
  - id: IMPLTS-07-012
    priority: MUST
    kind: project
    verification_debt: '#2575'
    statement: mypy MUST pass with zero errors.
    rationale: >-
      When a check allows some errors, a new error hides among the old ones. With zero
      errors as the limit, each new mypy error fails the check, and the contributor who
      caused it sees it at once.
    relationships:
    - rel_type: extends
      spec_id: IMPLTS-07-003
```
