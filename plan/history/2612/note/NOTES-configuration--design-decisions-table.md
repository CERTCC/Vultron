---
source: NOTES-configuration--design-decisions-table
timestamp: '2026-12-08T18:58:19.603574+00:00'
title: Design Decisions (table)
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — every row is a CFG requirement; the three bullets below the table stay in the note
**Superseded by:** CFG-01-001 to CFG-01-005, CFG-02-002 to CFG-02-008, CFG-03-001, CFG-03-002, CFG-04 (per-field validation), the SeedConfig requirement in specs/configuration.yaml; docs/reference/configuration.md

---

## Design Decisions

| Question | Decision | Rationale |
|----------|----------|-----------|
| Scope | All app config unified | Replace scattered `os.environ.get()` calls |
| Config file name | `config.yaml` at project root | Simple; overridable via `VULTRON_CONFIG` |
| Precedence | Env vars override YAML | 12-factor app convention |
| Implementation | `pydantic-settings` `BaseSettings` | Native env-var support, custom sources |
| Sections | Production config only | Seed/demo config stays separate |
| Loading API | `get_config()` factory + `reload_config()` | Mirrors `get_datalayer()` pattern |
| Env var naming | `VULTRON_` prefix + `__` nesting | `VULTRON_SERVER__BASE_URL` → `server.base_url` |
| Defaults | All fields have defaults | Zero-config startup |
| Validation | Per-field only | Keep loading fast and simple |
| FastAPI | `Depends(get_config)` + direct calls | Consistent with DataLayer injection |
