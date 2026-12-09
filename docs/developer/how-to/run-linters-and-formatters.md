---
stakeholder_type: [project-contributor]
---

# How to run formatters and linters

Use this guide to run the same formatting and linting flow maintainers expect before commit.

ruff formats and lints Python.
It reads its scope from `[tool.ruff]` in `pyproject.toml`, so neither command takes a path argument.

## Fix and format Python code first

Run:

```bash
uv run ruff check --fix
uv run ruff format
```

`--fix` applies only the safe autofixes: import sorting, unused imports and similar mechanical rewrites.

## Run the lint check next

Run:

```bash
uv run ruff check
```

A finding the fixer could not resolve needs a hand fix.
Do not add a `# noqa` to make it pass: a suppression needs a stated reason, and the ruleset is governed by `notes/lint-tooling.md`.

## Run the type checker

Run:

```bash
uv run pyright-changed
```

pyright is the project's only type checker.
`pyright-changed` runs it on the Python files your branch changed against `origin/main` and on the test files that import them, inside the scope `pyrightconfig.json` declares, and passes when no such file changed (PAD-18-026).
A run over a few files takes seconds.
Add `--list` to see the selected files, or `--base <branch>` when your branch targets another base.

pyright also fails on a `# type: ignore` that suppresses nothing (`reportUnnecessaryTypeIgnoreComment` in `pyrightconfig.json`).
Delete such a comment: an unneeded ignore can hide a later error on its line.

Run it after formatting, never before.
The formatter can wrap a line that ends in a `# type: ignore` or `# pyright: ignore`, which leaves the pragma on a different line from the code it suppressed.

CI's `Lint (pyright)` job checks the whole project on every push.
No local gate does, because a whole-project run costs minutes and enough memory to disturb a parallel test run (PAD-18-027).
An error in a file you did not change, such as a caller of a signature you changed, appears in that job.

## Lint markdown separately

Pass the Markdown files you changed:

```bash
./mdlint.sh notes/example.md docs/example.md
```

With file arguments, `mdlint.sh` lints and fixes only those files.
With no arguments, it lints every Markdown file in the checkout.
Either way it skips every `plan/history/` entry, a write-once record (HM-01-005), and every agent worktree under `.claude/worktrees/`, another session's checkout.

`ruff format` skips markdown by configuration.

## Troubleshooting

- If a type check reports an unused `# type: ignore` next to a new error on the line above, the formatter moved the pragma; put it back on the flagged line.
- If type checks fail unexpectedly, confirm your virtual environment is synced with `uv sync --dev`.
