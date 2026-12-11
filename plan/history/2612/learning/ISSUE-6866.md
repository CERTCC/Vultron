---
title: "A working tree read as main is only as current as the last thing that moved it"
type: learning
timestamp: "2026-12-07T23:30:00Z"
source: ISSUE-6866
signal: theme-candidate
---

**Trigger.** You build a tool, hook or check that answers "what is on `main`" by
reading files in a checkout, often the session's launch checkout.

**Claim.** Read `origin/main` itself (`git show`, `git archive`), or move the tree
by machine just before the read. An instruction that agents keep the checkout
current is not enough: a checkout that nothing moves drifts behind `main` while
it still looks like `main`, and every reader of it reports old code as fact.

**Evidence.** On 2026-12-07 the launch checkout `/app` was 178 commits behind
`origin/main`. The question checker's premise reader, which ran there, said merged
work was "not built"; the editor's language server, rooted there, reported names on
`main` as unknown; an orchestrator's grep of it read old code. The Epic #6509 run
saw the same drift, 13 days old (#6866). The fix moves `/app` by hook and points the
premise reader at a snapshot of `origin/main`.

**Corroboration to look for.** Another tool that reads a working tree as `main`:
for example a generator or audit run from the launch checkout, or a long-lived
container whose baked checkout no hook moves.

**Already closed**: 2026-12-11 — captured in `notes/devcontainer-tooling.md` § "The Launch Checkout Follows `origin/main` by Hook" and the AGENTS.md devcontainer row; the hook and the `origin/main` premise reader shipped with #6866.
Docs PR: https://github.com/CERTCC/Vultron/pull/7336.
