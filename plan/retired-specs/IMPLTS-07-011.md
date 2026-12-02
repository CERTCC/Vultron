# IMPLTS-07-011 (retired)

- **Retired**: 2026-12-02 (#6853)
- **Replacement**: IMPLTS-07-002
- **Why**: mypy is removed; pyright is the project's only type checker, run on changed files locally and on the whole project in CI (ADR-0221, Epic #6849 planning 2026-12-02)
- **Last text**:

```yaml
  - id: IMPLTS-07-011
    priority: MUST
    kind: project
    verification_debt: '#2575'
    statement: >-
      mypy MUST run in CI on every commit to `main` and on every pull request
      targeting `main`.
    rationale: >-
      A type check that runs only on a contributor's machine can be skipped or run on a
      different scope. When CI runs mypy on pull requests and on pushes to `main`, a
      type error is found before or when it reaches `main`.
    relationships:
    - rel_type: extends
      spec_id: IMPLTS-07-003
```
