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
"""Architecture test: no delegated or commit-caused activity omits what it answers.

ADR-0199 and CM-24-020: when the CASE_MANAGER carries out an act another
actor asked for, the activity names the asker in ``attributedTo`` and the
request it received in ``inReplyTo``, both exactly when the asker is not the
``actor``.  An ``attributedTo`` naming another actor with no ``inReplyTo`` is
a delegated act that does not say what it answers.

Every outbound activity core builds goes through a trigger-activity port
method (ARCH-01-004), so the check reads, under ``vultron/core/``, every call
of a port method that takes ``attributed_to``.  A call that passes an
``attributed_to`` crediting someone else — anything but literal ``None`` or
``self.actor_id``, the actor's own authorship — must also pass an
``in_reply_to`` that is not literal ``None``.  A ``**`` splat could carry
either keyword unseen, so it counts as crediting someone else.  That the two
values agree is the helper's guarantee (``delegated_authorship`` returns both
or neither, and raises on a distinct asker with no request), tested in
``test/core/behaviors/test_delegated_authorship.py``; this test checks that no
call site drops the second.

This is the one ``inReplyTo`` architecture test (#6464 AC-3).  It lists no
exemption for a delegated emit: every one on ``main`` has a received request
to name.  A new exemption names the issue that removes it, as a
``path::function`` key in :data:`_EXEMPT`, and the test asserts the sites
found equal the exemptions, so an entry whose site no longer offends fails
too (ARCH-18-001, ARCH-18-006).

It also checks every act a ledger commit causes (#6726, ADR-0204,
CM-24-023): the CASE_MANAGER's own case-file changes, built by the ledger
records port, its case copies, embargo announcements, cascade terminations
and full-case Invites.  Each names the received act that caused it in
``inReplyTo``, or nothing when it has no received cause (a trigger's own
act, or a clock decision, which runs with ``/activity`` hidden), so every
call of one of those port methods passes an ``in_reply_to``.  A helper that
takes an ``in_reply_to`` and hands it to one of them is read as one of them,
so its callers are checked in turn.  A site that passes literal ``None`` is
an act with no received cause, and is listed in
:data:`_NO_RECEIVED_CAUSE_EXEMPTIONS` with the reason; the RF-08 responses
keep their own ratchet, ``test_response_in_reply_to.py``.

Known gaps: a positional ``attributed_to`` or ``in_reply_to`` is not read;
every port method takes them by keyword in core.  The check reads that an
``in_reply_to`` expression is present, not its value: a conditional that can
yield ``None`` or a wrong variable passes here.  The per-emit tests marked
``CM-24-020`` assert the request each emit names.

The same rule is checked on the wire, over every example activity an
implementer copies (``_vocab_example_corpus``): one whose ``attributedTo``
names an actor other than its ``actor`` carries an ``inReplyTo``.
"""

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

from test.architecture import _corpus
from test.architecture._vocab_example_corpus import activity_examples
from vultron.primitives import same_actor_id

_CORE = _corpus.REPO_ROOT / "vultron" / "core"
_PORTS = _CORE / "ports" / "trigger_activity"

#: Ratchet: ``<path>::<function>`` of a delegated emit allowed to omit
#: ``in_reply_to``, mapped to the issue that removes it.  Empty: every
#: delegated emit names its request.  A new entry carries ``# owner: #N``
#: (ARCH-18-003).
_EXEMPT: dict[str, int] = {}


def _attribute_chain(node: ast.AST) -> str:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def _port_methods_taking_attribution() -> frozenset[str]:
    """Names of the trigger-activity port methods with an ``attributed_to``."""
    names: set[str] = set()
    for path in sorted(_PORTS.glob("*.py")):
        for node in ast.walk(_corpus.tree_of(path)):
            if isinstance(node, ast.FunctionDef) and any(
                p.arg == "attributed_to" for p in _corpus.parameters_of(node)
            ):
                names.add(node.name)
    return frozenset(names)


def _is_literal_none(value: ast.AST) -> bool:
    return isinstance(value, ast.Constant) and value.value is None


def _credits_another(kw: ast.keyword) -> bool:
    """A ``**`` splat, or an ``attributed_to`` that is not the actor's own."""
    if kw.arg is None:
        return True
    if kw.arg != "attributed_to":
        return False
    value = kw.value
    return not (
        _is_literal_none(value) or _attribute_chain(value) == "self.actor_id"
    )


def _names_request(call: ast.Call) -> bool:
    return any(
        kw.arg == "in_reply_to" and not _is_literal_none(kw.value)
        for kw in call.keywords
    )


def _enclosing_functions(
    tree: ast.AST,
) -> Iterator[tuple[ast.FunctionDef | ast.AsyncFunctionDef, ast.Call]]:
    """Each call in *tree* with the innermost function that holds it."""
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        inner = {
            id(c)
            for sub in ast.walk(fn)
            if sub is not fn
            and isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef))
            for c in ast.walk(sub)
        }
        for call in ast.walk(fn):
            if isinstance(call, ast.Call) and id(call) not in inner:
                yield fn, call


def _crediting_calls(
    path: Path, tree: ast.AST, methods: frozenset[str]
) -> Iterator[tuple[str, ast.Call]]:
    """``(<path>::<function>, call)`` for each port call crediting another."""
    rel = (
        path.relative_to(_corpus.REPO_ROOT).as_posix()
        if path.is_absolute()
        else str(path)
    )
    for fn, call in _enclosing_functions(tree):
        if not (
            isinstance(call.func, ast.Attribute) and call.func.attr in methods
        ):
            continue
        if any(_credits_another(kw) for kw in call.keywords):
            yield f"{rel}::{fn.name}", call


def _violations(
    path: Path, tree: ast.AST, methods: frozenset[str]
) -> list[str]:
    return [
        site
        for site, call in _crediting_calls(path, tree, methods)
        if not _names_request(call)
    ]


def _sites_with_attribution() -> Iterator[tuple[Path, ast.AST]]:
    for path, tree in _corpus.files_mentioning("attributed_to", under=_CORE):
        if _PORTS in path.parents:
            continue
        yield path, tree


@pytest.mark.spec("CM-24-002")
@pytest.mark.spec("CM-24-020")
@pytest.mark.spec("ARCH-18-001")
def test_every_delegated_emit_names_the_request_it_carries_out() -> None:
    methods = _port_methods_taking_attribution()
    found = {
        v
        for path, tree in _sites_with_attribution()
        for v in _violations(path, tree, methods)
    }
    assert found == set(_EXEMPT), (
        "an outbound activity credits another actor in attributed_to but"
        " names no request in in_reply_to (CM-24-020, ADR-0199), or an"
        " exemption no longer matches a site (ARCH-18-006):\n"
        f"  not exempted: {sorted(found - set(_EXEMPT))}\n"
        f"  stale exemption: {sorted(set(_EXEMPT) - found)}"
    )


def test_the_port_methods_read_include_every_delegated_emit() -> None:
    """The method set is read from the ports, so it cannot silently go empty."""
    methods = _port_methods_taking_attribution()
    assert {
        "invite_actor_to_case",
        "offer_case_ownership_transfer",
        "offer_case_participant_role",
        "propose_embargo",
    } <= methods


def test_the_scan_finds_the_known_delegated_emits() -> None:
    """Positive control: the scan reaches the emits it exists to police.

    With no exemption, an empty scan would pass; this pins that the role
    offer forward, the relay, the transfer Offer and the stub Invite are each
    read as crediting another actor.
    """
    methods = _port_methods_taking_attribution()
    seen = {
        call.func.attr
        for path, tree in _sites_with_attribution()
        for _, call in _crediting_calls(path, tree, methods)
        if isinstance(call.func, ast.Attribute)
    }
    assert {
        "invite_actor_to_case",
        "offer_case_ownership_transfer",
        "offer_case_participant_role",
        "propose_embargo",
    } <= seen, seen


_METHODS = frozenset({"propose_embargo"})


@pytest.mark.parametrize(
    "call",
    [
        "f.propose_embargo(attributed_to=a.attributed_to)",
        "f.propose_embargo(attributed_to=self.proposer, in_reply_to=None)",
        "f.propose_embargo(**extra)",
    ],
)
def test_detects_a_credit_with_no_request(call: str) -> None:
    tree = _corpus.parse_inline(f"def f(self):\n    {call}\n")
    assert _violations(Path("x.py"), tree, _METHODS)


@pytest.mark.parametrize(
    "call",
    [
        "f.propose_embargo(attributed_to=a.attributed_to,"
        " in_reply_to=a.in_reply_to)",
        "f.propose_embargo(attributed_to=None)",
        "f.propose_embargo(attributed_to=self.actor_id)",
        "f.propose_embargo(embargo_id=e)",
        "f.other(attributed_to=self.proposer)",
    ],
)
def test_accepts_a_credit_with_its_request_or_no_credit(call: str) -> None:
    tree = _corpus.parse_inline(f"def f(self):\n    {call}\n")
    assert not _violations(Path("x.py"), tree, _METHODS)


def _ref_ids(value: object) -> list[str]:
    """The ids *value* names: a bare id, an object, or a list of either."""
    if value is None:
        return []
    if isinstance(value, list):
        return [i for v in value for i in _ref_ids(v)]
    ref = value if isinstance(value, str) else getattr(value, "id_", None)
    return [ref] if isinstance(ref, str) else []


@pytest.mark.spec("CM-24-002")
@pytest.mark.spec("CM-24-020")
def test_no_example_activity_credits_another_actor_without_a_request() -> None:
    offenders = []
    for name, activity in sorted(activity_examples().items()):
        (actor,) = _ref_ids(activity.actor) or [""]
        credited = _ref_ids(getattr(activity, "attributed_to", None))
        if all(same_actor_id(c, actor) for c in credited):
            continue
        if not _ref_ids(getattr(activity, "in_reply_to", None)):
            offenders.append(name)
    assert not offenders, (
        "example activities credit another actor in attributedTo with no"
        f" inReplyTo (CM-24-020): {offenders}"
    )


# -- Acts a ledger commit causes (#6726, ADR-0204, CM-24-023) ----------------

_LEDGER_PORT = _PORTS / "ledger.py"

#: Ledger-port methods that build no commit-caused act, with the reason: each
#: is the committed act itself, not one its commit causes.
# permanent: ADR-0204 (an act that is itself the committed act has no cause)
_NOT_COMMIT_CAUSED_EXEMPTIONS: dict[str, str] = {
    "record_case_created": (
        "hands back the genesis Create the creation built; it is the act"
    ),
    "record_case_announced": (
        "the demo verb's own Announce, which the trigger commits as its act"
    ),
}

#: Port methods outside the ledger port that build a commit-caused act.
_OTHER_COMMIT_CAUSED = frozenset(
    {
        "announce_embargo",
        "announce_vulnerability_case",
        "invite_actor_to_full_case",
        "terminate_embargo",
    }
)

#: ``<path>::<Class.function>`` of a commit-caused emit that passes literal
#: ``None``: an act with no received cause (a trigger's own act, or a clock
#: decision), with the reason.
# permanent: RF-08-005 (an act with no received cause names none)
_NO_RECEIVED_CAUSE_EXEMPTIONS: dict[str, str] = {
    "vultron/core/behaviors/embargo/nodes/manager_commit.py"
    "::CommitEmbargoDecisionNode._record": (
        "the rows of the CASE_MANAGER's own embargo act, run by its trigger"
    ),
    "vultron/core/behaviors/embargo/nodes/manager_commit.py"
    "::CommitOwnConsentDecisionNode.update": (
        "the CASE_MANAGER's own consent, made by its trigger"
    ),
    "vultron/core/behaviors/embargo/nodes/terminate.py"
    "::SendTerminateEmbargoActivityNode._call_factory": (
        "a participant's own ask to the CASE_MANAGER, made by its trigger"
    ),
    "vultron/core/use_cases/triggers/embargo/terminate.py"
    "::SvcTerminateEmbargoUseCase._build_tree._build_activity": (
        "the actor's own termination, made by its trigger"
    ),
    "vultron/core/behaviors/embargo/nodes/expiry_commit.py"
    "::_CommitConsentRowDecisionNode.update": (
        "a clock decision: the row follows a deadline, not an act"
    ),
}


def _commit_caused_port_methods() -> frozenset[str]:
    """The port methods that build an act a ledger commit causes."""
    ledger = {
        node.name
        for node in ast.walk(_corpus.tree_of(_LEDGER_PORT))
        if isinstance(node, ast.FunctionDef)
        and node.name.startswith("record_")
    }
    return (
        frozenset(ledger - set(_NOT_COMMIT_CAUSED_EXEMPTIONS))
        | _OTHER_COMMIT_CAUSED
    )


def _called_name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    if isinstance(call.func, ast.Name):
        return call.func.id
    return None


def _in_reply_to(call: ast.Call) -> ast.expr | None:
    return next(
        (kw.value for kw in call.keywords if kw.arg == "in_reply_to"), None
    )


def _core_files_mentioning(*fragments: str) -> list[tuple[Path, ast.AST]]:
    return [
        (path, tree)
        for path, tree in _corpus.files_mentioning(*fragments, under=_CORE)
        if _PORTS not in path.parents
    ]


def _commit_caused_names() -> frozenset[str]:
    """The commit-caused port methods and the helpers that forward to them.

    A forwarder passes ``in_reply_to=in_reply_to``, so only files that
    mention the keyword can hold one.
    """
    return _with_forwarders(
        _commit_caused_port_methods(), _core_files_mentioning("in_reply_to")
    )


def _commit_caused_sites(
    names: frozenset[str],
) -> list[tuple[Path, ast.AST]]:
    """Every core file that calls one of *names*, named or not."""
    return _core_files_mentioning(*names)


def _with_forwarders(
    methods: frozenset[str], files: list[tuple[Path, ast.AST]]
) -> frozenset[str]:
    """*methods* plus every helper that hands its ``in_reply_to`` to one.

    A function with an ``in_reply_to`` parameter that passes it on, as
    ``in_reply_to=in_reply_to``, to a call of one of *methods* builds a
    commit-caused act for its caller, so its callers are checked too.
    """
    names = set(methods)
    while True:
        found = {
            fn.name
            for _, tree in files
            for fn in ast.walk(tree)
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
            and fn.name not in names
            and any(p.arg == "in_reply_to" for p in _corpus.parameters_of(fn))
            and any(
                isinstance(call, ast.Call)
                and _called_name(call) in names
                and isinstance(value := _in_reply_to(call), ast.Name)
                and value.id == "in_reply_to"
                for call in ast.walk(fn)
            )
        }
        if not found:
            return frozenset(names)
        names |= found


def _qualified_names(tree: ast.AST) -> dict[int, str]:
    """``id(function) -> "Class.function"`` (or ``"function"``) for *tree*."""
    names: dict[int, str] = {}

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                visit(child, f"{prefix}{child.name}.")
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                names[id(child)] = f"{prefix}{child.name}"
                visit(child, f"{prefix}{child.name}.")
            else:
                visit(child, prefix)

    visit(tree, "")
    return names


def _commit_caused_calls(
    path: Path, tree: ast.AST, names: frozenset[str]
) -> Iterator[tuple[str, ast.Call]]:
    """``(<path>::<Class.function>, call)`` for each call of one of *names*.

    Keyed on the class as well, so a listed ``update`` names one node's.
    """
    rel = (
        path.relative_to(_corpus.REPO_ROOT).as_posix()
        if path.is_absolute()
        else str(path)
    )
    qualified = _qualified_names(tree)
    for fn, call in _enclosing_functions(tree):
        if _called_name(call) in names:
            yield f"{rel}::{qualified.get(id(fn), fn.name)}", call


def _unnamed_causes(
    path: Path, tree: ast.AST, names: frozenset[str]
) -> tuple[set[str], set[str]]:
    """Sites that pass no ``in_reply_to``, and sites that pass literal ``None``."""
    missing: set[str] = set()
    literal_none: set[str] = set()
    for site, call in _commit_caused_calls(path, tree, names):
        value = _in_reply_to(call)
        if value is None:
            missing.add(site)
        elif _is_literal_none(value):
            literal_none.add(site)
    return missing, literal_none


@pytest.mark.spec("CM-24-023")
@pytest.mark.spec("RF-08-005")
@pytest.mark.spec("ARCH-18-001")
def test_every_commit_caused_emit_names_its_cause() -> None:
    names = _commit_caused_names()
    files = _commit_caused_sites(names)
    missing: set[str] = set()
    literal_none: set[str] = set()
    for path, tree in files:
        m, n = _unnamed_causes(path, tree, names)
        missing |= m
        literal_none |= n
    assert not missing, (
        "an act a ledger commit causes is built with no in_reply_to"
        f" (ADR-0204, CM-24-023): {sorted(missing)}"
    )
    assert literal_none == set(_NO_RECEIVED_CAUSE_EXEMPTIONS), (
        "a commit-caused act names no cause on a run that may have a"
        " received act, or a listed site no longer passes None"
        " (ARCH-18-006):\n"
        f"  not listed: {sorted(literal_none - set(_NO_RECEIVED_CAUSE_EXEMPTIONS))}\n"
        f"  stale: {sorted(set(_NO_RECEIVED_CAUSE_EXEMPTIONS) - literal_none)}"
    )


def test_every_commit_caused_port_method_takes_in_reply_to() -> None:
    """The scan's premise: each method it reads has the keyword to pass."""
    taking = {
        node.name
        for path in sorted(_PORTS.glob("*.py"))
        for node in ast.walk(_corpus.tree_of(path))
        if isinstance(node, ast.FunctionDef)
        and any(p.arg == "in_reply_to" for p in _corpus.parameters_of(node))
    }
    assert _commit_caused_port_methods() <= taking
    assert not set(_NOT_COMMIT_CAUSED_EXEMPTIONS) & taking


def test_the_scan_finds_the_known_commit_caused_emits() -> None:
    """Positive control: the scan reaches the emits it exists to police.

    The seating ``Add(CaseParticipant)``, a status ``Add``, a case-status
    snapshot, a consent row, a joiner's ``Announce(VulnerabilityCase)`` and
    the helpers that forward a cause are each read, so an empty scan
    cannot pass.
    """
    names = _commit_caused_names()
    files = _commit_caused_sites(names)
    assert {
        "record_case_participant_added",
        "record_participant_status_added",
        "record_case_status_added",
        "record_embargo_consent_created",
        "record_embargo_consent_updated",
        "announce_vulnerability_case",
        "commit_case_participant_added",
        "commit_participant_status_added",
        "consent_row_entry",
        "commit_and_apply_decision",
        "decide_commit_and_apply",
        "announce_case_to_peer",
        "broadcast_case_update",
    } <= names, names
    sites = {
        site
        for path, tree in files
        for site, _ in _commit_caused_calls(path, tree, names)
    }
    core = "vultron/core/behaviors"
    assert {
        f"{core}/case/nodes/invite_inert_participant.py"
        "::_SeatInertInviteeBase.update",
        f"{core}/case_status_snapshot.py::EmitCaseStatusUpdateNode.update",
        f"{core}/case/nodes/invite_ledger_backfill.py"
        "::EmitAnnounceCaseToInviteeNode.update",
        f"{core}/embargo/nodes/relay.py"
        "::RelayEmbargoInviteToEachNode._invite_where_legal",
        f"{core}/case/nodes/proposal_ledger.py"
        "::CommitNativeLedgerEntriesNode._commit_participant_records",
    } <= sites, sorted(sites)


_CAUSED = frozenset({"record_case_status_added", "forward"})


@pytest.mark.parametrize(
    "call",
    [
        "p.record_case_status_added(status=s)",
        "p.record_case_status_added(status=s, **extra)",
    ],
)
def test_detects_a_commit_caused_emit_with_no_cause(call: str) -> None:
    tree = _corpus.parse_inline(f"def f(self):\n    {call}\n")
    missing, _ = _unnamed_causes(Path("x.py"), tree, _CAUSED)
    assert missing == {"x.py::f"}


def test_reads_a_literal_none_cause_apart() -> None:
    tree = _corpus.parse_inline(
        "def f(self):\n    p.record_case_status_added(in_reply_to=None)\n"
    )
    assert _unnamed_causes(Path("x.py"), tree, _CAUSED) == (set(), {"x.py::f"})


def test_accepts_a_commit_caused_emit_that_names_a_cause() -> None:
    tree = _corpus.parse_inline(
        "def f(self):\n"
        "    p.record_case_status_added(in_reply_to=self._received_request_id())\n"
        "    forward(in_reply_to=r)\n"
    )
    assert _unnamed_causes(Path("x.py"), tree, _CAUSED) == (set(), set())


def test_a_helper_that_forwards_its_cause_is_read_as_an_emit() -> None:
    path = Path("x.py")
    tree = _corpus.parse_inline(
        "def helper(*, in_reply_to):\n"
        "    p.record_case_status_added(in_reply_to=in_reply_to)\n"
        "def caller(self):\n"
        "    helper()\n"
    )
    names = _with_forwarders(
        frozenset({"record_case_status_added"}), [(path, tree)]
    )
    assert "helper" in names
    missing, _ = _unnamed_causes(path, tree, names)
    assert missing == {"x.py::caller"}


def test_every_received_request_reader_maps_the_run_key() -> None:
    """Each node mixing in ``ReceivedRequestInputMixin`` reads ``/activity``.

    A subclass that rewrites its port remappings without the mixin's would
    read nothing and name no cause on a received run, and the AST scan above
    would still see an ``in_reply_to`` (CM-24-023).
    """
    import importlib
    import pkgutil

    from vultron.core import behaviors
    from vultron.core.behaviors.received_request import (
        ReceivedRequestInputMixin,
    )

    for module in pkgutil.walk_packages(
        behaviors.__path__, f"{behaviors.__name__}."
    ):
        importlib.import_module(module.name)

    def subclasses(cls: type) -> Iterator[type]:
        sub: type
        for sub in cls.__subclasses__():
            yield sub
            yield from subclasses(sub)

    readers = set(subclasses(ReceivedRequestInputMixin))
    assert readers, "no node mixes in the received-request reader"
    unmapped = sorted(
        cls.__qualname__
        for cls in readers
        if cls._domain_port_remappings().get("activity") != "/activity"  # type: ignore[attr-defined]
    )
    assert not unmapped, unmapped
