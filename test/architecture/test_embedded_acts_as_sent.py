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
"""Every factory that embeds an act embeds it exactly as sent (SIG-01-004).

An activity that embeds another act carries the JSON its author sent, the
author's proof included, never a serialization of a parsed copy (ADR-0222).
The factories do it through one helper, ``factories._held``.  This ratchet
builds every embedding factory from an act parsed from its signed body and
checks the embedded JSON is that body, proof included; a factory that
re-dumped the parsed copy would lose the proof and fail.  A new factory
taking an activity parameter, or reaching a ``_held`` helper from its
source, must be added to :data:`_EMBEDDERS`, so none is added unexamined,
and only ``_held`` may make a copy's AS2 form its received body.
"""

import ast
import json
import typing
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from test.architecture import _corpus
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from test.support.received import delivered_body
from vultron.adapters.outbox_sealed_body import OUTBOUND_DUMP_KWARGS
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.models.vulnerability_item import (
    VulnerabilityItem,
    VulnerabilityItemId,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2 import factories
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.actors import as_Organization
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

_FACTORIES_DIR = (
    Path(__file__).resolve().parents[2]
    / "vultron"
    / "wire"
    / "as2"
    / "factories"
)

#: The author of the act a reply embeds, and the actor that replies.
AUTHOR = "https://author.example/actors/author"
REPLIER = "https://replier.example/actors/replier"
CASE_ID = "https://author.example/cases/embedded"
_TAIL = LedgerPosition(log_index=3, entry_hash="ab" * 32)


def _case() -> as_VulnerabilityCase:
    return make(
        as_VulnerabilityCase,
        id_=CASE_ID,
        name="Embedded",
        stub_summary="A case to join",
        attributed_to=AUTHOR,
    )


def _replier() -> as_Organization:
    return make(as_Organization, id_=REPLIER, name="Replier")


def _as_sent(activity: as_Activity) -> as_Activity:
    """*activity* parsed from the signed body its author delivered."""
    return parse_activity(delivered_body(activity))


def _case_invite(author: str) -> as_Activity:
    return factories.rm_invite_to_case_activity(
        invitee=_replier(),
        case=_case(),
        roles=["vendor"],
        actor=author,
        to=[REPLIER],
        at=authored_at(),
    )


def _full_case_invite() -> as_Activity:
    return factories.rm_invite_to_full_case_activity(
        invitee=_replier(),
        case=_case(),
        ledger_tail=_TAIL,
        actor=AUTHOR,
        to=[REPLIER],
        at=authored_at(),
    )


def _embargo_invite(author: str) -> as_Activity:
    return factories.em_propose_embargo_activity(
        embargo=make(
            as_EmbargoEvent, context=CASE_ID, end_time=days_from_now(45)
        ),
        context=CASE_ID,
        actor=author,
        invitee=REPLIER,
        to=[REPLIER],
        at=authored_at(),
    )


def _recommendation() -> as_Activity:
    return factories.recommend_actor_activity(
        recommended=make(as_Organization, id_="https://peer.example/a/peer"),
        target=CASE_ID,
        actor=AUTHOR,
        to=[REPLIER],
        at=authored_at(),
    )


def _participant_offer() -> as_Activity:
    return factories.offer_case_participant_activity(
        recommended="https://peer.example/a/peer",
        target=CASE_ID,
        actor=AUTHOR,
        to=[REPLIER],
        at=authored_at(),
    )


def _role_offer() -> as_Activity:
    return factories.offer_case_participant_role_activity(
        role=CVDRole.VENDOR,
        target_actor=_replier(),
        case=CASE_ID,
        actor=AUTHOR,
        to=[REPLIER],
        at=authored_at(),
    )


def _ownership_offer(author: str) -> as_Activity:
    return factories.offer_case_ownership_transfer_activity(
        _case(), target=REPLIER, actor=author, to=[REPLIER], at=authored_at()
    )


def _content_offer() -> as_Activity:
    return factories.offer_vulnerability_item_to_case_activity(
        make(
            VulnerabilityItem,
            name="Overflow",
            ids=[VulnerabilityItemId.cve("CVE-2026-0002")],
        ),
        target=CASE_ID,
        actor=AUTHOR,
        to=[REPLIER],
        at=authored_at(),
    )


def _report_offer() -> as_Activity:
    return factories.rm_submit_report_activity(
        make(as_VulnerabilityReport, name="Report", attributed_to=AUTHOR),
        to=REPLIER,
        actor=AUTHOR,
        at=authored_at(),
    )


def _reply(name: str, **kwargs: Any) -> Callable[[as_Activity], Any]:
    factory = getattr(factories, name)
    return lambda act: factory(act, actor=REPLIER, at=authored_at(), **kwargs)


#: Every factory that embeds an act: what it answers, and how it is called.
#: An undo answers the replier's own act, parsed from the body its outbox
#: sealed, so it too is embedded as sent.
_EMBEDDERS: dict[
    str,
    tuple[Callable[[], as_Activity], Callable[[as_Activity], Any]],
] = {
    "rm_accept_invite_to_case_activity": (
        lambda: _case_invite(AUTHOR),
        _reply("rm_accept_invite_to_case_activity"),
    ),
    "rm_reject_invite_to_case_activity": (
        lambda: _case_invite(AUTHOR),
        _reply("rm_reject_invite_to_case_activity"),
    ),
    "rm_accept_full_case_invite_activity": (
        _full_case_invite,
        _reply("rm_accept_full_case_invite_activity", ledger_tail=_TAIL),
    ),
    "rm_tentative_reject_full_case_invite_activity": (
        _full_case_invite,
        _reply(
            "rm_tentative_reject_full_case_invite_activity", ledger_tail=_TAIL
        ),
    ),
    "rm_reject_full_case_invite_activity": (
        _full_case_invite,
        _reply("rm_reject_full_case_invite_activity", ledger_tail=_TAIL),
    ),
    "em_accept_embargo_activity": (
        lambda: _embargo_invite(AUTHOR),
        _reply("em_accept_embargo_activity", context=CASE_ID),
    ),
    "em_reject_embargo_activity": (
        lambda: _embargo_invite(AUTHOR),
        _reply("em_reject_embargo_activity", context=CASE_ID),
    ),
    "em_undo_embargo_invite_activity": (
        lambda: _embargo_invite(REPLIER),
        _reply("em_undo_embargo_invite_activity", context=CASE_ID),
    ),
    "accept_actor_recommendation_activity": (
        _recommendation,
        _reply("accept_actor_recommendation_activity", target=CASE_ID),
    ),
    "reject_actor_recommendation_activity": (
        _recommendation,
        _reply("reject_actor_recommendation_activity", target=CASE_ID),
    ),
    "accept_case_participant_offer_activity": (
        _participant_offer,
        _reply("accept_case_participant_offer_activity", target=CASE_ID),
    ),
    "reject_case_participant_offer_activity": (
        _participant_offer,
        _reply("reject_case_participant_offer_activity", target=CASE_ID),
    ),
    "accept_case_participant_role_activity": (
        _role_offer,
        _reply("accept_case_participant_role_activity"),
    ),
    "reject_case_participant_role_activity": (
        _role_offer,
        _reply("reject_case_participant_role_activity"),
    ),
    "accept_case_ownership_transfer_activity": (
        lambda: _ownership_offer(AUTHOR),
        _reply("accept_case_ownership_transfer_activity"),
    ),
    "reject_case_ownership_transfer_activity": (
        lambda: _ownership_offer(AUTHOR),
        _reply("reject_case_ownership_transfer_activity"),
    ),
    "undo_case_ownership_transfer_activity": (
        lambda: _ownership_offer(REPLIER),
        _reply("undo_case_ownership_transfer_activity"),
    ),
    "accept_case_content_offer_activity": (
        _content_offer,
        _reply("accept_case_content_offer_activity"),
    ),
    "reject_case_content_offer_activity": (
        _content_offer,
        _reply("reject_case_content_offer_activity"),
    ),
    "rm_read_report_activity": (
        _report_offer,
        _reply("rm_read_report_activity"),
    ),
    "rm_validate_report_activity": (
        _report_offer,
        _reply("rm_validate_report_activity"),
    ),
    "rm_invalidate_report_activity": (
        _report_offer,
        _reply("rm_invalidate_report_activity"),
    ),
    "rm_close_report_activity": (
        _report_offer,
        _reply("rm_close_report_activity"),
    ),
    "announce_admitted_act_activity": (
        lambda: _case_invite(AUTHOR),
        _reply("announce_admitted_act_activity", case=CASE_ID),
    ),
    "refusal_notice_activity": (
        lambda: _case_invite(AUTHOR),
        lambda act: factories.refusal_notice_activity(
            act.received_evidence or {},
            "refused for the test",
            actor=REPLIER,
            at=authored_at(),
        ),
    ),
}

#: Factories that take an activity but embed nothing: they read it.
_READERS = frozenset(
    {
        "is_ledger_request",
        "ledger_position_case_ids",
        "named_case_ids",
        "object_states_its_own_position",
        "parse_submit_report_offer",
        "sender_sequence_case_ids",
    }
)


def _takes_an_activity(function: Callable[..., Any]) -> bool:
    hints = typing.get_type_hints(function)
    hints.pop("return", None)
    return any(_names_an_activity(hint) for hint in hints.values())


def _names_an_activity(hint: Any) -> bool:
    if isinstance(hint, type):
        return issubclass(hint, as_Activity)
    return any(_names_an_activity(arg) for arg in typing.get_args(hint))


def _activity_factories() -> set[str]:
    """Every public factory with a parameter typed as an activity."""
    return {
        name
        for name in factories.__all__
        if callable(function := getattr(factories, name))
        and not isinstance(function, type)
        and _takes_an_activity(function)
    }


#: The ``factories._held`` helpers that embed an act as sent.
_HELD_HELPERS = frozenset({"as_answered", "embedded_as_received"})


def _held_callers() -> set[str]:
    """Every public factory that reaches a ``_held`` helper.

    Read from the source, not from names or signatures: a function calls a
    helper, or calls a function of its own module that does.  So a factory
    that embeds through ``_held`` is found whatever it is called and
    whatever it takes, the refusal notice's received body included.
    """
    found: set[str] = set()
    for path, tree in _corpus.all_trees(_FACTORIES_DIR):
        if path.name == "_held.py":
            continue
        calls = {
            node.name: {
                name
                for call in ast.walk(node)
                if isinstance(call, ast.Call)
                and (name := _corpus.callee_name(call.func))
            }
            for node in ast.iter_child_nodes(tree)
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        }
        reaching = set(_HELD_HELPERS)
        while grown := {
            name
            for name, callees in calls.items()
            if name not in reaching and callees & reaching
        }:
            reaching |= grown
        found |= {name for name in calls if name in reaching}
    return found & set(factories.__all__)


@pytest.mark.spec("SIG-01-004")
def test_every_embedding_factory_is_checked():
    """A factory that takes an activity or embeds through ``_held`` is
    checked below, unless it only reads the activity; and every entry below
    is such a factory, so a renamed or retired one cannot linger."""
    takers = _activity_factories() | _held_callers()
    assert takers >= _READERS, f"stale readers: {sorted(_READERS - takers)}"
    discovered = takers - _READERS
    assert discovered == set(_EMBEDDERS), (
        f"unchecked: {sorted(discovered - set(_EMBEDDERS))}; add each to"
        " _EMBEDDERS, so the ratchet checks it embeds the act as sent"
        f" (SIG-01-004).  Stale: {sorted(set(_EMBEDDERS) - discovered)}"
    )
    assert _held_callers(), "discovery found no factory calling _held"


@pytest.mark.spec("SIG-01-004")
@pytest.mark.parametrize("name", sorted(_EMBEDDERS))
def test_every_embedding_factory_embeds_the_act_as_sent(name: str):
    build_answered, build_reply = _EMBEDDERS[name]
    received = _as_sent(build_answered())

    reply = build_reply(received)

    embedded = json.loads(reply.model_dump_json(**OUTBOUND_DUMP_KWARGS))[
        "object"
    ]
    assert embedded == received.received_evidence
    assert "proof" in embedded, "the author's proof travels with the act"


@pytest.mark.spec("SIG-01-004")
def test_only_the_shared_helper_embeds_a_copy_as_received():
    """No factory keeps a way of its own to embed an act (ADR-0222)."""
    elsewhere = {
        str(path.relative_to(_FACTORIES_DIR)): [
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "inlined_as_received"
        ]
        for path, tree in _corpus.files_mentioning(
            "inlined_as_received", under=_FACTORIES_DIR
        )
        if path.name != "_held.py"
    }
    calls = {path: lines for path, lines in elsewhere.items() if lines}
    assert not calls, (
        f"{calls} embed a copy as received outside factories._held:"
        " use as_answered or embedded_as_received"
    )
