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

"""Hindsight marks that grade nothing because no participant of the case
chose the step under an embargo it agreed to: chance (#6672, ADR-0236).

An exploit made public or attacks observed (X, A) are chance whatever the
advice, and so is the public becoming aware of the vul (P), unless the
embargo ended on its own terms at or before that entry (the user's rulings
D10 and D18).  Only the first publication makes the case public; a later one
changes no state (D1).  A P that its publisher's own status states it
published deliberately is graded by its own rules
(``test_hindsight_publication.py``); these cases state none.
"""

import pytest

from test.measure.advice.hindsight_cases import (
    _BEFORE,
    _EXPLOIT,
    _OWNER,
    _PUBLIC,
    _PUBLISH,
    _VENDOR,
    _mark,
    _no_point_wanted,
    _point,
    _scored,
    _state,
    stub_goals,
)
from test.measure.history.builders import (
    CM,
    OWNER,
    VENDOR,
    Ledger,
    exit_embargo,
    participant,
    publish,
    seat_vendor,
    status,
)
from vultron.core.states.cs import CS_pxa
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.advice import (
    HindsightMark,
    NarrativeMark,
    hindsight_mark,
)
from vultron.measure.advice.hindsight import (
    CHANCE_EVENT,
    FORCED_BY_EXPLOIT,
    GRADED,
    NO_KNOWN_PUBLISHER,
    NO_STATE_CHANGE,
    PointBefore,
    embargo_ended_on_own_terms,
)
from vultron.measure.history import (
    derive_case_steps,
)
from vultron.measure.standing import (
    CSOption,
    StandingGap,
    case_point,
)


@pytest.mark.spec("SHD-09-012")
def test_an_exploit_made_public_is_chance() -> None:
    point = _point(_scored(_PUBLISH), _scored(_EXPLOIT))
    mark = _mark(_state(pxa=CS_pxa.pXa), point)
    assert mark.mark is HindsightMark.CHANCE
    assert (mark.option, mark.note) == (_EXPLOIT, CHANCE_EVENT)


@pytest.mark.spec("SHD-09-012")
def test_attacks_no_open_option_makes_are_still_chance() -> None:
    mark = _mark(_state(pxa=CS_pxa.pxA), _point(_scored(_PUBLISH)))
    assert mark.mark is HindsightMark.CHANCE
    assert mark.note == CHANCE_EVENT


@pytest.mark.spec("SHD-09-015")
def test_making_the_vul_public_is_graded_as_the_option_it_is(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """After an embargo that ended on its own terms, the vul becoming public
    is a participant's publication: the case manager adopting the public
    state is graded by the open option that makes it."""
    stub_goals(monkeypatch)
    case_managers = _scored(
        _PUBLISH.model_copy(update={"participant": _OWNER}),
        unscored="rm.close by the owner changes no vendor's state",
    )
    point = _point(_scored(_PUBLISH), case_managers)
    mark = _mark(_PUBLIC, point, actor=_OWNER, ended_on_own_terms=True)
    assert mark.mark is HindsightMark.NOT_BEATEN
    assert mark.option == _PUBLISH


@pytest.mark.parametrize(
    ("before", "after"),
    [(CS_pxa.pXa, CS_pxa.PXa), (CS_pxa.pXA, CS_pxa.PXA)],
    ids=["after an exploit", "after an exploit and attacks"],
)
@pytest.mark.parametrize(
    "ended_on_own_terms",
    [False, True],
    ids=["no own-terms end", "after an own-terms end"],
)
def test_public_awareness_a_public_exploit_forced_is_chance(
    before: CS_pxa, after: CS_pxa, ended_on_own_terms: bool
) -> None:
    """X forces P: the public is aware the vul exists, and no participant
    chose it, even where the advice lists a public-awareness option, and
    even after an embargo that ended on its own terms (SHD-09-013 before
    SHD-09-015)."""

    no_point_wanted = _no_point_wanted("a forced event reads no point")
    mark = hindsight_mark(
        3,
        _state(pxa=before),
        _state(pxa=after),
        no_point_wanted,
        ended_on_own_terms=ended_on_own_terms,
    )
    assert (mark.mark, mark.note) == (HindsightMark.CHANCE, FORCED_BY_EXPLOIT)
    assert mark.option is None


def test_the_vul_becoming_public_with_no_known_publisher_is_chance() -> None:
    """With no public exploit and no embargo that ended on its own terms
    before it, and no publisher stating it published deliberately, the
    ledger cannot tell a publication from a leak."""

    no_point_wanted = _no_point_wanted("a chance event reads no point")
    mark = hindsight_mark(3, _BEFORE, _PUBLIC, no_point_wanted)
    assert (mark.mark, mark.note) == (
        HindsightMark.CHANCE,
        NO_KNOWN_PUBLISHER,
    )


# -- the embargo's end before the vul became public, over real ledgers ---


def _vendor_case(*, with_embargo: bool = True) -> Ledger:
    ledger = Ledger()
    if with_embargo:
        ledger.standard_genesis()
    else:
        ledger.genesis(
            [
                participant(
                    OWNER,
                    [status("owner-r", OWNER, "RECEIVED")],
                    roles=("CASE_OWNER",),
                )
            ],
            with_embargo=False,
        )
    seat_vendor(ledger, VENDOR, "Vf")
    return ledger


def _publication_mark(ledger: Ledger) -> NarrativeMark:
    """The mark of the CASE_MANAGER making *ledger*'s case public next,
    graded by the real options before it."""
    point = PointBefore.of(case_point(ledger.case_ledger()))
    log_index = publish(ledger, "Pxa")
    history, steps = derive_case_steps(ledger.case_ledger())
    return hindsight_mark(
        log_index,
        steps[-2],
        steps[-1],
        lambda: point,
        CM,
        ended_on_own_terms=embargo_ended_on_own_terms(history, log_index),
    )


#: The cause of an embargo that reached its end time (ADR-0203).
_END_TIME_REACHED = {"kind": "END_TIME_REACHED"}


@pytest.mark.parametrize(
    "cause",
    [_END_TIME_REACHED, {"kind": "FIX_READY"}],
    ids=["its end time", "a fix ready"],
)
def test_publication_after_an_embargo_ended_on_its_own_terms_is_graded(
    cause: dict[str, str],
) -> None:
    """ExOwn before P: the publication is the advice's option, graded."""
    ledger = _vendor_case()
    exit_embargo(ledger, cause=cause)
    mark = _publication_mark(ledger)
    assert mark.mark in GRADED
    assert isinstance(mark.option, CSOption)
    assert mark.option.event is CSEvent.P


def test_an_embargo_ended_on_its_own_terms_counts_from_its_own_entry() -> None:
    """ExOwn counts at the entry that ends the embargo, not before it, so
    an entry at that log index is at or after it."""
    ledger = _vendor_case()
    ended = exit_embargo(ledger, cause=_END_TIME_REACHED)
    history = ledger.history()
    assert embargo_ended_on_own_terms(history, ended)
    assert not embargo_ended_on_own_terms(history, ended - 1)


def test_publication_with_no_embargo_is_chance() -> None:
    mark = _publication_mark(_vendor_case(with_embargo=False))
    assert (mark.mark, mark.note) == (
        HindsightMark.CHANCE,
        NO_KNOWN_PUBLISHER,
    )


@pytest.mark.parametrize(
    "cause",
    [None, {"kind": "THREAT_SIGNAL", "signals": ["X"]}, {"kind": "OTHER"}],
    ids=["no cause", "a threat signal", "another cause"],
)
def test_publication_after_an_early_terminated_embargo_is_chance(
    cause: dict[str, list[str] | str] | dict[str, str] | None,
) -> None:
    ledger = _vendor_case()
    exit_embargo(ledger, cause=cause)
    mark = _publication_mark(ledger)
    assert (mark.mark, mark.note) == (
        HindsightMark.CHANCE,
        NO_KNOWN_PUBLISHER,
    )


_GAPPED = _point(gap=StandingGap(missing_log_indices=[2]), judged=None)


@pytest.mark.parametrize(
    "point",
    [_point(_scored(_PUBLISH)), None, _GAPPED],
    ids=["open options", "no point", "after a hole"],
)
@pytest.mark.parametrize(
    "after",
    [CS_pxa.PXa, CS_pxa.pXa, CS_pxa.pxA],
    ids=["exploit and public awareness at once", "an exploit", "attacks"],
)
def test_chance_is_chance_whatever_advice_is_open(
    point: PointBefore | None, after: CS_pxa
) -> None:
    """D10: an exploit made public or attacks observed are chance, and so is
    the public becoming aware in the entry that makes the exploit public,
    even beside an open publication; with no advice open, or none after
    a hole, they are still chance, not unadvised acts."""
    mark = _mark(_state(pxa=after), point)
    assert (mark.mark, mark.note) == (HindsightMark.CHANCE, CHANCE_EVENT)
    assert mark.option is None


@pytest.mark.parametrize(
    ("cause", "graded"),
    [(_END_TIME_REACHED, True), (None, False)],
    ids=["ended on its own terms", "ended early"],
)
def test_the_vul_becoming_public_where_the_embargo_ended_is_graded_so(
    cause: dict[str, str] | None, graded: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D18's fourth case: the embargo ends on its own terms in the very
    entry that makes the case public, so that entry is graded as the
    publication option; an early end there leaves it chance."""
    ledger = _vendor_case()
    ended = exit_embargo(ledger, cause=cause)
    stub_goals(monkeypatch)
    point = _point(_scored(_PUBLISH))
    mark = hindsight_mark(
        ended,
        _BEFORE,
        _PUBLIC,
        lambda: point,
        _VENDOR,
        ended_on_own_terms=embargo_ended_on_own_terms(ledger.history(), ended),
    )
    if graded:
        assert (mark.mark, mark.option) == (HindsightMark.NOT_BEATEN, _PUBLISH)
    else:
        assert (mark.mark, mark.note) == (
            HindsightMark.CHANCE,
            NO_KNOWN_PUBLISHER,
        )


def test_a_later_publication_changes_no_state_and_is_no_change() -> None:
    """D1: publishing is any publication, but only the first makes the case
    public; a later one changes no state, so its line is no change (#6888)."""
    ledger = _vendor_case()
    exit_embargo(ledger, cause=_END_TIME_REACHED)
    first = _publication_mark(ledger)
    again = _publication_mark(ledger)
    assert first.mark in GRADED
    assert (again.mark, again.note) == (
        HindsightMark.NO_CHANGE,
        NO_STATE_CHANGE,
    )
