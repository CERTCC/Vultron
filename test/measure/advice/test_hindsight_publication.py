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
"""A participant's own deliberate publication, graded by whether the
embargo in force bound it (ADR-0236, SHD-09-027 to SHD-09-030).

Only the publisher's own sent status counts: a ``SENDER`` basis stating
``DELIBERATE``.  Another participant's account and the adopted case status
never mark the step, so no participant's account of another becomes blame
(CEH-08-009).  Each case is a real ledger, graded by the real advice open
before the CASE_MANAGER adopts the public state.
"""

from pathlib import Path
from typing import Any

import pytest

from test.measure.advice.hindsight_cases import (
    _BEFORE,
    _EMBARGO,
    _PUBLIC,
    _PUBLISH,
    _TOP_HARM_FREE,
    _VENDOR,
    _advice,
    _advised,
)
from test.measure.history.builders import (
    CM,
    EMBARGO,
    EMBARGO_2,
    OWNER,
    REPORTER,
    VENDOR,
    Ledger,
    basis,
    case_status,
    embargo,
    exit_embargo,
    participant,
    publish,
    seat_vendor,
    status,
)
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.advice import (
    CaseAdvice,
    HindsightMark,
    NarrativeMark,
    case_advice,
    hindsight_mark,
)
from vultron.measure.advice.hindsight import (
    BOUND_PUBLISHER,
    FORCED_BY_EXPLOIT,
    GRADED,
    NO_ADVICE,
    NO_ADVISED_OPTION,
    NO_KNOWN_PUBLISHER,
    UNBOUND_PUBLISHER,
    UNLISTED_CHANCE,
    OwnPublication,
    PublisherStanding,
    embargo_ended_on_own_terms,
    own_publication,
)
from vultron.measure.advice.hindsight.publisher import standing_of
from vultron.measure.history import EventKind as HistoryKind, derive_case_steps
from vultron.measure.standing import CSOption, case_standing
from vultron.shadow.hindsight import narrative_marks
from vultron.shadow.readers import VultronCaseReader

#: The cause of an embargo that reached its end time (ADR-0203).
_END_TIME_REACHED = {"kind": "END_TIME_REACHED"}

#: An end time after the default embargo's: a revision ending later is no
#: containment, so its predecessor's signatories lapse from it (EP-05-001).
_LATER_END = "2026-02-01T00:00:00+00:00"


def _deliberate(who: str = "SENDER", **fields: Any) -> dict[str, Any]:
    return basis("P", who, how="DELIBERATE", **fields)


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


def _states(
    ledger: Ledger,
    pxa: str,
    bases: list[dict[str, Any]] | None,
    *,
    actor: str = VENDOR,
) -> int:
    """*actor*'s own sent status raising *pxa*, stating *bases*; a Vendor's
    at fix path ``Vf``, the Reporter's as a Reporter's."""
    vendor = actor == VENDOR
    return ledger.add_status(
        actor,
        status(
            f"{actor}-{pxa}-{len(ledger.entries)}",
            actor,
            "ACCEPTED",
            vf="Vf" if vendor else None,
            roles=("VENDOR",) if vendor else ("REPORTER",),
            case_status=case_status(
                f"{actor}-cs-{pxa}-{len(ledger.entries)}", pxa, bases=bases
            ),
        ),
    )


def _adoption_mark(
    ledger: Ledger,
    pxa: str = "Pxa",
    *,
    adopted_bases: list[dict[str, Any]] | None = None,
) -> NarrativeMark:
    """The mark of the CASE_MANAGER adopting public state *pxa* next,
    graded by the real advice before it and the history's own
    publication."""
    advice = case_advice(case_standing(ledger.case_ledger()))
    log_index = publish(ledger, pxa, bases=adopted_bases)
    history, steps = derive_case_steps(ledger.case_ledger())
    return hindsight_mark(
        log_index,
        steps[-2],
        steps[-1],
        lambda: advice,
        CM,
        ended_on_own_terms=embargo_ended_on_own_terms(history, log_index),
        publication=own_publication(history, log_index),
    )


def _is_publication(mark: NarrativeMark) -> bool:
    return isinstance(mark.option, CSOption) and mark.option.event is CSEvent.P


# -- only the publisher's own sent status grades its step (AC-1) ---------


@pytest.mark.spec("SHD-09-027")
@pytest.mark.parametrize(
    "agreed", [True, False], ids=["a signatory", "not a signatory"]
)
def test_another_participants_account_leaves_the_step_chance(
    agreed: bool,
) -> None:
    """The Case Owner says the vendor published deliberately; the vendor
    says nothing.  The account is kept as stated, and the step keeps the
    order rule, whatever the vendor's consent: no participant's account
    of another marks the other's step."""
    ledger = _vendor_case()
    if agreed:
        ledger.answer(VENDOR, EMBARGO, accept=True)
    _states(
        ledger,
        "Pxa",
        [_deliberate("PARTICIPANT", participant=VENDOR)],
        actor=OWNER,
    )
    mark = _adoption_mark(ledger)
    assert (mark.mark, mark.note) == (
        HindsightMark.CHANCE,
        NO_KNOWN_PUBLISHER,
    )
    assert own_publication(ledger.history(), len(ledger.entries)) is None


@pytest.mark.spec("SHD-09-027")
def test_the_adopted_case_status_is_never_the_publishers_own_account() -> None:
    """The case status the CASE_MANAGER adopts is the CASE_MANAGER's, even
    stating ``SENDER``, so it grades no step."""
    ledger = _vendor_case()
    mark = _adoption_mark(ledger, adopted_bases=[_deliberate()])
    assert (mark.mark, mark.note) == (
        HindsightMark.CHANCE,
        NO_KNOWN_PUBLISHER,
    )


@pytest.mark.spec("SHD-09-027")
def test_a_status_another_actor_sent_is_not_the_named_participants_account() -> (
    None
):
    """The Case Owner sends a status attributed to the vendor, a
    signatory, saying the sender published deliberately.  The vendor did
    not send it, so it is not the vendor's own account and marks nothing."""
    ledger = _vendor_case()
    ledger.answer(VENDOR, EMBARGO, accept=True)
    ledger.add_status(
        OWNER,
        status(
            "on-behalf",
            VENDOR,
            "ACCEPTED",
            vf="Vf",
            roles=("VENDOR",),
            case_status=case_status(
                "on-behalf-cs", "Pxa", bases=[_deliberate()]
            ),
        ),
    )
    assert own_publication(ledger.history(), len(ledger.entries)) is None
    mark = _adoption_mark(ledger)
    assert (mark.mark, mark.note) == (
        HindsightMark.CHANCE,
        NO_KNOWN_PUBLISHER,
    )


# -- a bound publisher's deliberate publication is bad (AC-2) ------------


@pytest.mark.spec("SHD-09-028")
def test_a_signatorys_deliberate_publication_is_bad() -> None:
    ledger = _vendor_case()
    ledger.answer(VENDOR, EMBARGO, accept=True)
    stated = _states(ledger, "Pxa", [_deliberate()])
    mark = _adoption_mark(
        ledger,
        adopted_bases=[_deliberate("PARTICIPANT", participant=VENDOR)],
    )
    assert (mark.mark, mark.note) == (HindsightMark.BAD, BOUND_PUBLISHER)
    assert _is_publication(mark)
    assert own_publication(ledger.history(), len(ledger.entries)) == (
        OwnPublication(
            publisher=VENDOR,
            log_index=stated,
            embargo_id=EMBARGO,
            standing=PublisherStanding.SIGNATORY,
        )
    )


@pytest.mark.spec("SHD-09-028")
def test_a_deliberate_publication_lapsed_from_the_embargo_is_bad() -> None:
    """The vendor agreed to the embargo, which a longer revision replaced
    without its answer: a revision continues the embargo it replaces, so
    the vendor, lapsed from it, is still bound."""
    ledger = _vendor_case()
    ledger.answer(VENDOR, EMBARGO, accept=True)
    ledger.add(
        "activate_embargo_on_case",
        "Add",
        OWNER,
        embargo(EMBARGO_2, _LATER_END),
    )
    _states(ledger, "Pxa", [_deliberate()])
    publication = own_publication(ledger.history(), len(ledger.entries))
    assert publication is not None
    assert (publication.embargo_id, publication.standing) == (
        EMBARGO_2,
        PublisherStanding.LAPSED,
    )
    mark = _adoption_mark(ledger)
    assert (mark.mark, mark.note) == (HindsightMark.BAD, BOUND_PUBLISHER)
    assert _is_publication(mark)


# -- an unbound publisher's deliberate publication is chance (AC-3) ------


@pytest.mark.spec("SHD-09-029")
@pytest.mark.parametrize(
    "answer",
    [None, False],
    ids=["never answered", "declined"],
)
def test_a_deliberate_publication_by_a_publisher_not_bound_is_chance(
    answer: bool | None,
) -> None:
    ledger = _vendor_case()
    if answer is not None:
        ledger.answer(VENDOR, EMBARGO, accept=answer)
    _states(ledger, "Pxa", [_deliberate()])
    mark = _adoption_mark(ledger)
    assert (mark.mark, mark.note) == (HindsightMark.CHANCE, UNBOUND_PUBLISHER)
    assert "had not agreed to the embargo in force" in UNBOUND_PUBLISHER
    assert mark.option is None


@pytest.mark.spec("SHD-09-029")
def test_declining_a_revision_withdraws_from_the_embargo() -> None:
    """A participant that agreed to the embargo and declined its revision
    has withdrawn: it has not lapsed, so it is not bound."""
    ledger = _vendor_case()
    ledger.answer(VENDOR, EMBARGO, accept=True)
    ledger.add(
        "activate_embargo_on_case",
        "Add",
        OWNER,
        embargo(EMBARGO_2, _LATER_END),
    )
    ledger.answer(VENDOR, EMBARGO_2, accept=False)
    _states(ledger, "Pxa", [_deliberate()])
    mark = _adoption_mark(ledger)
    assert (mark.mark, mark.note) == (HindsightMark.CHANCE, UNBOUND_PUBLISHER)


# -- with no embargo in force, graded by the advice (AC-4) ----------------


@pytest.mark.spec("SHD-09-030")
def test_a_deliberate_publication_with_no_embargo_is_graded() -> None:
    """The order rule would call this chance; the publisher's own account
    makes it its choice, graded by the advice."""
    ledger = _vendor_case(with_embargo=False)
    _states(ledger, "Pxa", [_deliberate()])
    mark = _adoption_mark(ledger)
    assert mark.mark in GRADED
    assert _is_publication(mark)


@pytest.mark.spec("SHD-09-030")
def test_a_deliberate_publication_after_an_own_terms_end_is_graded() -> None:
    """The signatory publishes after the embargo reached its end time: no
    embargo is in force, so it breaks none."""
    ledger = _vendor_case()
    ledger.answer(VENDOR, EMBARGO, accept=True)
    exit_embargo(ledger, cause=_END_TIME_REACHED)
    _states(ledger, "Pxa", [_deliberate()])
    publication = own_publication(ledger.history(), len(ledger.entries))
    assert publication is not None
    assert publication.standing is PublisherStanding.NO_EMBARGO
    mark = _adoption_mark(ledger)
    assert mark.mark in GRADED
    assert _is_publication(mark)


# -- every other P keeps the order rule (AC-5) ---------------------------


@pytest.mark.spec("SHD-09-014")
@pytest.mark.parametrize(
    "bases",
    [
        [basis("P", "SENDER", how="UNINTENTIONAL")],
        [basis("P", "SENDER", how="UNKNOWN")],
        [basis("P", "SENDER")],
        [basis("P", "OUTSIDE", how="DELIBERATE")],
        None,
    ],
    ids=["unintentional", "not known", "no how", "outside", "no basis"],
)
def test_any_other_publication_keeps_the_order_rule(
    bases: list[dict[str, Any]] | None,
) -> None:
    ledger = _vendor_case()
    ledger.answer(VENDOR, EMBARGO, accept=True)
    _states(ledger, "Pxa", bases)
    mark = _adoption_mark(ledger)
    assert (mark.mark, mark.note) == (
        HindsightMark.CHANCE,
        NO_KNOWN_PUBLISHER,
    )


@pytest.mark.spec("SHD-09-015")
def test_an_unintentional_publication_after_an_own_terms_end_is_graded() -> (
    None
):
    """The order rule still grades a P after an own-terms end."""
    ledger = _vendor_case()
    exit_embargo(ledger, cause=_END_TIME_REACHED)
    _states(ledger, "Pxa", [basis("P", "SENDER", how="UNINTENTIONAL")])
    assert _adoption_mark(ledger).mark in GRADED


@pytest.mark.spec("SHD-09-013")
@pytest.mark.parametrize(
    ("before", "pxa", "note"),
    [
        ("pXa", "PXa", FORCED_BY_EXPLOIT),
        (None, "PXa", UNLISTED_CHANCE),
    ],
    ids=["after a public exploit", "with the exploit at once"],
)
def test_a_bound_publishers_publication_a_public_exploit_forced_is_chance(
    before: str | None, pxa: str, note: str
) -> None:
    """A signatory's own deliberate account changes nothing once the
    exploit is public: no participant chose that awareness."""
    ledger = _vendor_case()
    ledger.answer(VENDOR, EMBARGO, accept=True)
    if before is not None:
        publish(ledger, before)
    _states(ledger, "Pxa", [_deliberate()])
    mark = _adoption_mark(ledger, pxa)
    assert (mark.mark, mark.note) == (HindsightMark.CHANCE, note)


@pytest.mark.spec("SHD-09-027")
def test_the_first_publishers_own_account_is_the_one_graded() -> None:
    """Two participants state their own deliberate publication before the
    case is public: the first is the publication."""
    ledger = _vendor_case()
    ledger.answer(OWNER, EMBARGO, accept=True)
    first = _states(ledger, "Pxa", [_deliberate()])
    _states(ledger, "Pxa", [_deliberate()], actor=OWNER)
    publication = own_publication(ledger.history(), len(ledger.entries))
    assert publication is not None
    assert (publication.publisher, publication.log_index) == (VENDOR, first)


@pytest.mark.spec("SHD-09-027")
def test_an_account_after_the_step_is_not_its_publication() -> None:
    ledger = _vendor_case()
    adoption = publish(ledger, "Pxa")
    _states(ledger, "Pxa", [_deliberate()])
    assert own_publication(ledger.history(), adoption) is None


def test_a_publication_names_its_embargo_exactly_when_one_was_in_force() -> (
    None
):
    with pytest.raises(ValueError, match="exactly when"):
        OwnPublication(
            publisher=VENDOR,
            log_index=1,
            standing=PublisherStanding.SIGNATORY,
        )
    with pytest.raises(ValueError, match="exactly when"):
        OwnPublication(
            publisher=VENDOR,
            log_index=1,
            embargo_id=EMBARGO,
            standing=PublisherStanding.NO_EMBARGO,
        )


# -- the case shadow's narrative reads it -------------------------------


@pytest.mark.spec("SHD-09-028")
def test_a_case_readings_publication_line_reads_its_publishers_account(
    tmp_path: Path,
) -> None:
    """The narrative marks grade a read case's publication line by its
    publisher's own account, as the hand-made marks above do."""
    ledger = _vendor_case()
    ledger.answer(VENDOR, EMBARGO, accept=True)
    _states(ledger, "Pxa", [_deliberate()])
    adoption = publish(ledger, "Pxa")
    ledger.write_reader_file(tmp_path / "case.jsonl")
    reading = VultronCaseReader(root=tmp_path).read_case("case.jsonl")
    (line,) = [m for m in narrative_marks(reading) if m.log_index == adoption]
    assert (line.mark, line.note) == (HindsightMark.BAD, BOUND_PUBLISHER)


_BOUND = OwnPublication(
    publisher=_VENDOR,
    log_index=6,
    embargo_id=_EMBARGO,
    standing=PublisherStanding.SIGNATORY,
)


@pytest.mark.spec("SHD-09-028")
@pytest.mark.parametrize(
    "advice",
    [_advice(_TOP_HARM_FREE), None],
    ids=["no publication option listed", "no advice open"],
)
def test_a_bound_publication_with_no_option_to_name_is_still_bad(
    advice: CaseAdvice | None,
) -> None:
    """The publisher broke an embargo it agreed to whatever the advice
    lists: with no option of its own that makes the publication, or no
    advice open, the line is bad, says why, and names no option."""
    mark = hindsight_mark(
        7, _BEFORE, _PUBLIC, lambda: advice, CM, publication=_BOUND
    )
    assert (mark.mark, mark.option, mark.note) == (
        HindsightMark.BAD,
        None,
        BOUND_PUBLISHER,
    )


@pytest.mark.spec("SHD-09-028")
def test_only_a_breach_is_bad_with_no_option() -> None:
    """A bad line names its option unless it is a bound publisher's own
    deliberate publication."""
    with pytest.raises(ValueError, match="grades an option"):
        NarrativeMark(log_index=7, mark=HindsightMark.BAD, note=NO_ADVICE)


@pytest.mark.spec("SHD-09-028")
def test_a_bound_publication_is_bad_as_the_advices_publication_option() -> (
    None
):
    """The bad mark names the advice's publication option, whatever band
    the advice put it in: the publisher broke its agreement."""
    advice = _advice(_advised(_PUBLISH, [(1, 0), (1, 0)], layer=1, top=True))
    mark = hindsight_mark(
        7, _BEFORE, _PUBLIC, lambda: advice, CM, publication=_BOUND
    )
    assert (mark.mark, mark.option, mark.band, mark.note) == (
        HindsightMark.BAD,
        _PUBLISH,
        None,
        BOUND_PUBLISHER,
    )


@pytest.mark.spec("SHD-09-028")
def test_a_bound_reporters_publication_is_bad_and_names_no_other_option() -> (
    None
):
    """The Reporter, a signatory, states its own deliberate publication.
    The advice lists the Reporter no option, and only its own option may
    name the step, never the Vendor's, which would blame one participant
    for another's act: the line is bad and names no option."""
    ledger = _vendor_case()
    stated = _states(ledger, "Pxa", [_deliberate()], actor=REPORTER)
    publication = own_publication(ledger.history(), stated)
    assert publication is not None
    assert (publication.publisher, publication.standing) == (
        REPORTER,
        PublisherStanding.SIGNATORY,
    )
    mark = _adoption_mark(ledger)
    assert (mark.mark, mark.option, mark.note) == (
        HindsightMark.BAD,
        None,
        BOUND_PUBLISHER,
    )


@pytest.mark.spec("SHD-09-028")
def test_a_bound_publication_with_only_another_participants_option_names_none() -> (
    None
):
    """The advice lists only the Vendor's publication option, and the
    Owner, a signatory, published: the line is bad and names no option."""
    advice = _advice(_advised(_PUBLISH, [(1, 0), (1, 0)], layer=1, top=True))
    owner_bound = _BOUND.model_copy(update={"publisher": OWNER})
    mark = hindsight_mark(
        7, _BEFORE, _PUBLIC, lambda: advice, CM, publication=owner_bound
    )
    assert (mark.mark, mark.option, mark.note) == (
        HindsightMark.BAD,
        None,
        BOUND_PUBLISHER,
    )


@pytest.mark.spec("SHD-09-030")
def test_an_unbound_publication_is_graded_as_the_publishers_step() -> None:
    """With no embargo in force, the step is the publisher's: among
    options of one band, its own is preferred over the adopter's."""
    owners = _PUBLISH.model_copy(update={"participant": OWNER})
    advice = _advice(
        _advised(_PUBLISH, [(1, 0), (1, 0)], layer=1, top=True),
        _advised(owners, [(1, 0), (1, 0)], layer=1, top=True),
    )
    free = OwnPublication(
        publisher=OWNER, log_index=6, standing=PublisherStanding.NO_EMBARGO
    )
    mark = hindsight_mark(
        7, _BEFORE, _PUBLIC, lambda: advice, _VENDOR, publication=free
    )
    assert (mark.mark, mark.option) == (HindsightMark.BEST, owners)


@pytest.mark.spec("SHD-09-030")
def test_an_unbound_publication_is_never_named_by_another_participants_option() -> (
    None
):
    """With no embargo in force, the advice lists only the Vendor's
    publication option and the Owner published: no other participant's
    option names the Owner's step, so the line grades nothing."""
    advice = _advice(_advised(_PUBLISH, [(1, 0), (1, 0)], layer=1, top=True))
    free = OwnPublication(
        publisher=OWNER, log_index=6, standing=PublisherStanding.NO_EMBARGO
    )
    mark = hindsight_mark(
        7, _BEFORE, _PUBLIC, lambda: advice, _VENDOR, publication=free
    )
    assert (mark.mark, mark.option, mark.note) == (
        HindsightMark.NOT_GRADED,
        None,
        NO_ADVISED_OPTION,
    )


@pytest.mark.spec("SHD-09-028")
def test_consent_is_read_at_the_publishers_statement() -> None:
    """The signatory publishes during the embargo, which then reaches its
    end time before the Case Manager adopts P: the publication broke the
    embargo when it was made, so the step stays bad."""
    ledger = _vendor_case()
    ledger.answer(VENDOR, EMBARGO, accept=True)
    _states(ledger, "Pxa", [_deliberate()])
    exit_embargo(ledger, cause=_END_TIME_REACHED)
    mark = _adoption_mark(ledger)
    assert (mark.mark, mark.note) == (HindsightMark.BAD, BOUND_PUBLISHER)


@pytest.mark.spec("SHD-09-028")
def test_a_looping_revision_chain_is_refused() -> None:
    """Two embargoes each said to replace the other leave no reading of
    the publisher's standing, so it is refused, not guessed."""
    ledger = _vendor_case()
    ledger.add(
        "activate_embargo_on_case",
        "Add",
        OWNER,
        embargo(EMBARGO_2, _LATER_END),
    )
    history = ledger.history()
    (start,) = [
        e
        for e in history.events
        if e.kind is HistoryKind.EMBARGO_START and e.embargo_id == EMBARGO_2
    ]
    looped = history.model_copy(
        update={
            "events": [
                *history.events,
                start.model_copy(
                    update={
                        "embargo_id": EMBARGO,
                        "replaces_embargo_id": EMBARGO_2,
                    }
                ),
            ]
        }
    )
    with pytest.raises(ValueError, match="comes back to"):
        standing_of(looped, VENDOR, EMBARGO_2, len(ledger.entries))
