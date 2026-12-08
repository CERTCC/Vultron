#!/usr/bin/env python

#  Copyright (c) 2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  ("Third Party Software"). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University
"""Architecture test: case resolution goes through the unified helpers.

ADR-0087 unifies the "what to do when a case cannot be resolved" decision into
two canonical helpers in ``vultron/core/behaviors/helpers/case_resolution.py``:

- :func:`require_case` (``_require_case`` on the four DataLayer base classes) —
  **Regime 1**, authoritative coordination: an unresolvable case is an anomaly,
  reported as a single canonical ``Status.FAILURE`` at ``error`` level.
- :func:`resolve_case_replica` (``_resolve_case_replica``) — **Regime 2**,
  replica-apply of a remote ledger entry against a partial local store: an
  absent case is a routine skip (``Status.SUCCESS``, ``debug`` level).

Every other BT node that coordinates an existing case MUST use one of these
helpers instead of hand-rolling ``read_case(...) -> None -> Status.*``, which is
the per-site drift (#3101, silent / ``debug`` / ``warning`` / ``SUCCESS`` /
``FAILURE`` at random) that ADR-0087 eliminates.

This test flags every direct ``.read_case(`` call under
``vultron/core/behaviors/`` (except ``helpers/case_resolution.py``, which *is* the unified
implementation), keyed by ``(relative_path, class-qualified function name)``.
The ``KNOWN_ALLOWLIST`` enumerates the sites that deliberately do NOT route
through the helpers, each falling into one of four examined categories:

- **Regime 2 / optional / best-effort seed** — absence is a legitimate skip
  (partial replica, optional enrichment). Cannot use ``require_case`` (which
  fails); ``resolve_case_replica`` is used where the node has ``self`` typed as
  a DataLayer node, but a few sites read directly for a bespoke skip verdict.
- **Regime 3 / case-under-construction** — the case may legitimately not exist
  yet (creation flows, idempotency probes, optional addressing enrichment).
- **Lenient guard / diagnostic** — the node returns ``FAILURE`` only to *signal*
  that an action is required; an unresolvable case means "nothing to do" →
  ``SUCCESS``, and the node never fails the tree on absence.
- **Module-level resolver** — a bare ``def`` taking ``datalayer``/``dl`` rather
  than a node, so it cannot call ``self._require_case``; it fails via ``None``
  return and the calling node returns ``FAILURE``.

``KNOWN_ALLOWLIST`` is a pinned exemption set, not a ratchet (ARCH-18-005):
each category is a permanent ADR-0087 regime, so the list has no empty end state
and grows when a new site falls into one.

The allowlist is **exact and per-call**: each entry sanctions exactly one
``read_case`` in that scope. A new direct ``read_case`` site fails the test
(route it through the helpers, or add it to ``KNOWN_ALLOWLIST`` with a category
comment); a *second* ``read_case`` added inside an already-allowlisted scope
fails too (the call count exceeds the one sanctioned); and an allowlist entry
whose call no longer appears also fails (remove it).

Spec: ADR-0087 (``docs/adr/0087-case-resolution-disposition-policy.md``).
Related: #3101, #2701, ADR-0073.
"""

import ast
from collections import Counter

from test.architecture import _corpus

_BEHAVIORS_ROOT = _corpus.REPO_ROOT / "vultron" / "core" / "behaviors"
_HELPERS = _BEHAVIORS_ROOT / "helpers" / "case_resolution.py"


class _ReadCaseScopeVisitor(ast.NodeVisitor):
    """Count ``.read_case(`` calls per class-qualified scope.

    ``counts`` is the per-scope call count; ``scopes`` (the set of scopes with
    at least one call) is derived from it for the detector-validation tests.
    Counting rather than set-collapsing is deliberate: the allowlist sanctions
    *one* call per listed scope, so a second unsanctioned ``read_case`` added
    inside an already-allowlisted scope still trips the check.
    """

    def __init__(self) -> None:
        self._stack: list[str] = []
        self.counts: Counter[str] = Counter()

    @property
    def scopes(self) -> set[str]:
        return set(self.counts)

    def _enter(self, node: ast.AST) -> None:
        self._stack.append(node.name)  # type: ignore[attr-defined]
        self.generic_visit(node)
        self._stack.pop()

    visit_ClassDef = _enter
    visit_FunctionDef = _enter
    visit_AsyncFunctionDef = _enter

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == "read_case":
            self.counts[".".join(self._stack) or "<module>"] += 1
        self.generic_visit(node)


def _read_case_scopes(tree: ast.AST) -> set[str]:
    """Return the class-qualified scope names holding a direct read_case call."""
    visitor = _ReadCaseScopeVisitor()
    visitor.visit(tree)
    return visitor.scopes


def _read_case_counts(tree: ast.AST) -> Counter[str]:
    """Return direct read_case call counts keyed by class-qualified scope."""
    visitor = _ReadCaseScopeVisitor()
    visitor.visit(tree)
    return visitor.counts


def _collect_sites() -> Counter[tuple[str, str]]:
    """Return read_case call counts keyed by ``(relpath, scope)`` under behaviors/."""
    sites: Counter[tuple[str, str]] = Counter()
    for py_file, tree in _corpus.files_mentioning(
        ".read_case(", under=_BEHAVIORS_ROOT
    ):
        if py_file == _HELPERS:
            continue
        rel = py_file.relative_to(_corpus.REPO_ROOT).as_posix()
        for scope, count in _read_case_counts(tree).items():
            sites[(rel, scope)] += count
    return sites


# ---------------------------------------------------------------------------
# Sanctioned direct-read_case sites (ADR-0087). Each entry is examined and
# carries an inline comment at the call site naming its regime. Categories:
#   R2  = Regime 2 / optional / best-effort seed (absence is a legitimate skip)
#   R3  = Regime 3 / case-under-construction / idempotency probe / optional
#         addressing enrichment
#   LEN = lenient guard / diagnostic (never fails the tree on absence)
#   MOD = module-level resolver (bare `dl`, fails via None -> caller FAILURE)
# ---------------------------------------------------------------------------
_NODES = "vultron/core/behaviors/case/nodes"

# permanent: ADR-0087 (Regime 2, Regime 3, lenient-guard and module-resolver sites)
KNOWN_ALLOWLIST: frozenset[tuple[str, str]] = frozenset(
    {
        # R3 — idempotency probes / audit-best-effort / seeds during the
        # CaseActor's proposal-received construction flow. Relocated (not added)
        # from case_proposal_received_tree.py to nodes/ submodules and renamed
        # to public names by #3457 (BTND-07-003); the read_case sites are
        # unchanged.
        (
            f"{_NODES}/proposal_participants.py",
            "AddCaseActorParticipantNode.update",
        ),
        (
            f"{_NODES}/proposal_participants.py",
            "AddOwnerParticipantNode.update",
        ),
        (
            f"{_NODES}/proposal_reporter.py",
            "AddReporterParticipantNode._already_has_participant",
        ),
        (
            f"{_NODES}/proposal_ledger.py",
            "CommitNativeLedgerEntriesNode.update",
        ),
        (
            f"{_NODES}/proposal_consent.py",
            "SeedReporterSignatoryNode._resolve_participant",
        ),
        # R3 — case-under-construction: an absent candidate case is skipped,
        # and no stored case means the Selector creates one (#4650).
        (
            f"{_NODES}/proposal_case_resolution.py",
            "LoadExistingCaseNode._find_case",
        ),
        # Module-level resolver — a bare ``def``: a case it does not hold
        # gets no stub Invite, so it raises ``VultronNotFoundError`` and the
        # emitting node fails (CM-17-010, ADR-0205).
        (f"{_NODES}/invite_actor_emit.py", "build_stub_invite"),
        # R3 — addressing: a ``{case}/participants`` address names a case the
        # receiver may not hold; then it does not belong to it, so the
        # addressee door guard reads the copy as unaddressed (HP-01-005).
        (f"{_NODES}/addressee.py", "_belongs_to_collection"),
        (
            f"{_NODES}/ownership_transfer.py",
            "EmitProposeCaseOwnershipTransferNode._call_factory",
        ),
        (
            f"{_NODES}/ownership_offer_reply_emit.py",
            "_EmitOwnershipAnswerNode._call_factory",
        ),
        # R3 — the genesis ``create_case`` entry is committed alongside case
        # creation, so the case is not readable yet on that one commit. Absence
        # is expected and MUST NOT fail: it only means the CLP-14-006
        # claimed-timestamp check has no parent timestamp to compare against and
        # is skipped, while every other check still applies. ``_require_case``
        # would turn the genesis commit into a FAILURE (ISSUE-2824).
        (
            "vultron/core/behaviors/sync/nodes/chain.py",
            "CreateLogEntryNode.update",
        ),
        # R3 — role gate opted into ``case_may_be_absent``: an invitee holds
        # no replica before the Announce (MV-10-004), so absence means "not
        # the CASE_MANAGER" (FAILURE at debug), not an anomaly.
        (
            f"{_NODES}/conditions.py",
            "CheckIsCaseManagerNode.update",
        ),
        # R3 — condition testing "already a participant"; absent => FAILURE.
        (
            f"{_NODES}/suggest_actor/conditions.py",
            "ActorAlreadyParticipantNode.update",
        ),
        # R2 — defer-to-downstream / optional lookup.
        (
            f"{_NODES}/participant/trigger_validation.py",
            "ValidateTriggerTransitionsNode.update",
        ),
        # LEN — lenient guards / diagnostics; never fail the tree on absence.
        (
            "vultron/core/behaviors/status/nodes/cs_invariant_diagnostic.py",
            "PxaEmInvariantDiagnosticNode._compose",
        ),
        (
            "vultron/core/behaviors/status/nodes/threat_termination.py",
            "_ThreatTerminationSkipConditionNode._case_status_from_datalayer",
        ),
        (
            "vultron/core/behaviors/status/nodes/threat_termination.py",
            "_ThreatTerminationSkipConditionNode.update",
        ),
        # MOD — module-level resolvers (bare `dl`); fail via None -> caller.
        (f"{_NODES}/participant/common.py", "_create_and_attach_participant"),
        (f"{_NODES}/suggest_actor/emit.py", "_resolve_owner_recipient"),
        (f"{_NODES}/vfd_role_guards.py", "_resolve_actor_roles"),
        # MOD — shared by the CASE_MANAGER's commit-and-apply helper and the
        # replica copy slots, so it takes a bare `dl`; it raises
        # VultronNotFoundError on absence (the replica slot resolves the case
        # Regime 2 first).
        (
            "vultron/core/behaviors/embargo_case_file.py",
            "read_embargo_case_file",
        ),
        # MOD — shared by a received use case, a trigger, a replay node and a
        # BT node, so it takes a bare `dl`; it raises VultronNotFoundError on
        # absence.
        (
            "vultron/core/behaviors/embargo/proposal_index.py",
            "record_embargo_proposal_index",
        ),
        # lenient — a write's skip guard: when it cannot read the case it
        # answers "not skipped", and the Regime 1 write that follows reports
        # the missing case once; reporting it in the guard too logged it twice
        # (ADR-0087, #6553).
        (
            "vultron/core/behaviors/case/nodes/case_lookup.py",
            "CaseIdInputPortMixin._peek_case",
        ),
        # lenient — sender-verification gate: a missing/unseeded case is the
        # bootstrap window and MUST pass through (SUCCESS) rather than FAIL, so
        # it reads leniently instead of via Regime 1 _require_case. Authority is
        # still resolved role-based via resolve_case_manager_id (ADR-0088).
        (
            "vultron/core/behaviors/sender_entitlement/case_manager.py",
            "SenderIsCaseManagerNode.update",
        ),
        # lenient — sender-verification gate: a reply to an ownership-transfer
        # or role Offer for a case this store does not hold names nothing to
        # check the sender's standing against. That is a refusal of the
        # sender, logged at warning, not a Regime 1 local anomaly logged at
        # error (CM-21-011, CM-21-015, CM-33-005).
        (
            "vultron/core/behaviors/sender_entitlement/addressee.py",
            "_case_and_manager",
        ),
        # lenient — a trigger's case lookup: a case this store does not hold
        # is the trigger's not-found refusal (HTTP 404), recorded for the use
        # case to raise, not a Regime 1 local anomaly logged at error
        # (BT-25-009).
        (
            "vultron/core/behaviors/trigger_lookups.py",
            "RequireTriggerCaseNode.update",
        ),
        # LEN — post-RM-close PEC step in Reject-Invite effects. By the time
        # this read_case fires the participant's RM transition has already
        # succeeded; a missing case (should not happen in practice) simply
        # means no active embargo to decline, so the PEC step is skipped and
        # the tree succeeds. _require_case would fail the tree instead, which
        # is wrong disposition here (ADR-0114, CM-11-007).
        (
            f"{_NODES}/invite_reject_participant.py",
            "ApplyInviteRejectToParticipantNode._after_commit",
        ),
    }
)


def test_case_resolution_routes_through_helpers() -> None:
    """Direct read_case sites in behaviors/ must be helper-based or allowlisted.

    See the module docstring for the ADR-0087 regime policy and the four
    allowlist categories.
    """
    actual = _collect_sites()
    # Each KNOWN_ALLOWLIST entry sanctions exactly one read_case in that scope.
    expected: Counter[tuple[str, str]] = Counter(
        dict.fromkeys(KNOWN_ALLOWLIST, 1)
    )
    new_sites = actual - expected
    resolved = expected - actual

    diff_lines: list[str] = []
    if new_sites:
        diff_lines.append(
            "NEW or EXTRA direct read_case sites (route case resolution through"
            " require_case/_require_case (Regime 1) or resolve_case_replica"
            " (Regime 2) per ADR-0087; if the site is a deliberate Regime 2/3/"
            "lenient/module-resolver exception, add it to KNOWN_ALLOWLIST with"
            " a category comment):"
        )
        for p, s in sorted(new_sites):
            total = actual[(p, s)]
            sanctioned = expected.get((p, s), 0)
            suffix = (
                f"  ({total} calls, {sanctioned} sanctioned — an extra"
                " read_case was added to an already-allowlisted scope)"
                if sanctioned
                else ""
            )
            diff_lines.append(f"  + {p}::{s}{suffix}")
    if resolved:
        diff_lines.append(
            "RESOLVED sites (remove these from KNOWN_ALLOWLIST — the direct"
            " read_case no longer appears, e.g. it was migrated to a helper):"
        )
        diff_lines.extend(f"  - {p}::{s}" for p, s in sorted(resolved))

    assert actual == expected, "\n\n" + "\n".join(diff_lines)


# ---------------------------------------------------------------------------
# Synthetic detector-validation tests
# ---------------------------------------------------------------------------


def test_detector_flags_method_read_case() -> None:
    """The scanner reports the class-qualified scope of a read_case call."""
    tree = _corpus.parse_inline(
        "class FooNode:\n"
        "    def update(self):\n"
        "        case = self.datalayer.read_case(self.case_id)\n"
        "        return case\n"
    )
    assert _read_case_scopes(tree) == {"FooNode.update"}


def test_detector_flags_module_level_read_case() -> None:
    """A module-level resolver's read_case is reported under its function name."""
    tree = _corpus.parse_inline(
        "def _resolve(dl, case_id):\n    return dl.read_case(case_id)\n"
    )
    assert _read_case_scopes(tree) == {"_resolve"}


def test_detector_ignores_other_reads() -> None:
    """Non-read_case DataLayer calls (read, list_objects) are not flagged."""
    tree = _corpus.parse_inline(
        "class FooNode:\n"
        "    def update(self):\n"
        "        obj = self.datalayer.read(self.obj_id)\n"
        "        items = self.datalayer.list_objects('X')\n"
    )
    assert _read_case_scopes(tree) == set()


def test_detector_counts_multiple_read_case_in_scope() -> None:
    """Two read_case calls in one scope are counted, not collapsed to one.

    This is what lets the check catch a second unsanctioned read_case added
    inside an already-allowlisted scope.
    """
    tree = _corpus.parse_inline(
        "class FooNode:\n"
        "    def update(self):\n"
        "        a = self.datalayer.read_case(self.case_id)\n"
        "        b = self.datalayer.read_case(self.other_id)\n"
    )
    assert _read_case_counts(tree) == Counter({"FooNode.update": 2})
