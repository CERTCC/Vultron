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

"""A published mitigation or detection: an option of the standing record,
and a graded step in hindsight (#7328, ADR-0228).

The standing lists publishing a mitigation and publishing a detection for
each participant that holds the coordinator's controller of case advice,
until that fact is published, so the next-actions list and the hindsight
marks read the same options case advice offers.  The entry that records
the first published fact is graded goal by goal against the options open
before it; a later publication of the same kind records no fact and grades
nothing.  Each case is a hand-built ledger, as no committed recording
admits a case reference (``test/measure/history/test_defense.py``).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from test.measure.advice.hindsight_cases import (
    _ACCEPTED,
    _BEFORE,
    _EMBARGO,
    _FIXED,
    _PUBLIC,
    _state,
)
from test.measure.history.builders import (
    CM,
    OWNER,
    REPORTER,
    VENDOR,
    Ledger,
    add_reference,
    case_reference,
    publish,
    seat_vendor,
    status,
)
from vultron.core.states.cs import CS_pxa
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.enums.roles import CVDRole
from vultron.measure.advice import HindsightMark, NarrativeMark, case_goals
from vultron.measure.advice.hindsight import (
    NO_ADVISED_OPTION,
    NO_STATE_CHANGE,
    NO_STATED_PUBLISHER,
    VERDICT_MARKS,
    no_step,
    recorded_defense_facts,
    recorded_defense_publishers,
)
from vultron.measure.advice.hindsight.taken import (
    Machine,
    first_changed,
    machine_of,
)
from vultron.measure.advice.options import OFFERED_DEFENSE_EVENTS
from vultron.measure.baselines import Availability, EventKind
from vultron.measure.history import EventKind as HistoryKind, ReachedState
from vultron.measure.standing import (
    DefenseOption,
    DefenseTrigger,
    NoJointStep,
    PECOption,
    StandingRecord,
    case_standing,
    defense_options,
    joint_step,
    scored_option,
    standing_prefix,
)
from vultron.shadow.dashboard.view.next_actions import (
    participant_next_actions,
)
from vultron.shadow.hindsight import narrative_marks
from vultron.shadow.readers import VultronCaseReader

K = EventKind
MITIGATION = DefenseTrigger.PUBLISH_MITIGATION
DETECTION = DefenseTrigger.PUBLISH_DETECTION

_TAGS = {MITIGATION: "mitigation", DETECTION: "signature"}


def _vendor_case() -> Ledger:
    """A vendor validates and accepts the report under the default
    embargo, with no fix yet and the vul not public."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    ledger.add_status(VENDOR, status("v-Va", VENDOR, "VALID", vf="Vf"))
    ledger.add_status(VENDOR, status("v-Ac", VENDOR, "ACCEPTED", vf="Vf"))
    return ledger


def _publish(
    ledger: Ledger,
    trigger: DefenseTrigger,
    n: int = 1,
    publisher: str = CM,
) -> int:
    """The CASE_MANAGER admits a public reference of *trigger*'s defense,
    which states *publisher* as its resource's publisher (CM-05-031)."""
    return add_reference(
        ledger,
        case_reference(
            f"urn:uuid:ref-{trigger}-{n}",
            _TAGS[trigger],
            visibility="public_not_disclosing",
            publisher=publisher,
        ),
    )


def _record(ledger: Ledger) -> StandingRecord:
    return case_standing(ledger.case_ledger())


def _defenses_of(record: StandingRecord, participant: str) -> set[str]:
    standing = record.for_participant(participant)
    assert standing is not None
    return {o.name for o in standing.defense_options}


def _marks(ledger: Ledger, tmp_path: Path) -> dict[int, NarrativeMark]:
    ledger.write_reader_file(tmp_path / "case.jsonl")
    reading = VultronCaseReader(root=tmp_path).read_case("case.jsonl")
    return {m.log_index: m for m in narrative_marks(reading)}


# -- the standing lists both publications ------------------------------


@pytest.mark.spec("SHD-06-012")
def test_each_coordinator_may_publish_a_mitigation_and_a_detection() -> None:
    """The Case Manager and the Case Owner hold the coordinator's
    controller, so each lists both publications; the Vendor and the
    Reporter list none, as case advice names neither for them."""
    record = _record(_vendor_case())
    both = {"defense.publish_mitigation", "defense.publish_detection"}
    assert _defenses_of(record, CM) == both
    assert _defenses_of(record, OWNER) == both
    assert _defenses_of(record, VENDOR) == set()
    assert _defenses_of(record, REPORTER) == set()


@pytest.mark.spec("SHD-06-012")
def test_the_standing_lists_each_publication_case_advice_offers() -> None:
    """Every published defense case advice offers the coordinator is a
    scored option of the standing record, by the same joint step."""
    ledger = _vendor_case()
    record = _record(ledger)
    goals = case_goals(record, ledger.history())
    offered = {
        str(j.option.event)
        for j in goals.judgments
        if not isinstance(j.option, PECOption)
        and j.option.event.kind in OFFERED_DEFENSE_EVENTS
    }
    assert offered == {"Mpub", "Dtpub"}
    listed = [
        s
        for s in record.options
        if isinstance(s.option, DefenseOption) and s.option.participant == CM
    ]
    assert [s.option.trigger for s in listed] == [MITIGATION, DETECTION]
    assert all(s.changes is not None and s.unscored is None for s in listed)


@pytest.mark.spec("SHD-06-012")
def test_a_publication_is_listed_until_its_fact_is_published() -> None:
    """A private mitigation leaves its publication open, from available; a
    published one leaves only the detection's."""
    ledger = _vendor_case()
    add_reference(ledger, case_reference("urn:uuid:ref-m", "mitigation"))
    record = _record(ledger)
    assert record.case is not None
    assert record.case.mitigation is Availability.AVAILABLE
    standing = record.for_participant(CM)
    assert standing is not None
    (mitigation, _) = standing.defense_options
    assert (mitigation.trigger, mitigation.source) == (
        MITIGATION,
        Availability.AVAILABLE,
    )
    _publish(ledger, MITIGATION)
    record = _record(ledger)
    assert _defenses_of(record, CM) == {"defense.publish_detection"}


@pytest.mark.spec("SHD-06-010")
def test_the_next_actions_list_shows_both_publications() -> None:
    entries = participant_next_actions(_record(_vendor_case()), CM)
    names = {e.option.name for e in entries if e.option is not None}
    assert {"defense.publish_mitigation", "defense.publish_detection"} <= (
        names
    )


def test_a_defense_option_causes_its_facts_and_refuses_a_republication() -> (
    None
):
    """From none, a publication also makes its fact available
    (CEH-12-008); a published defense has no option (SHD-05-024)."""
    fresh = DefenseOption(
        participant=CM, trigger=MITIGATION, source=Availability.NONE
    )
    assert fresh.facts == {K.MITIGATION_PUBLISHED, K.MITIGATION}
    assert fresh.destination is Availability.PUBLISHED
    available = DefenseOption(
        participant=CM, trigger=DETECTION, source=Availability.AVAILABLE
    )
    assert available.facts == {K.DETECTION_PUBLISHED}
    with pytest.raises(ValidationError, match="changes no state"):
        DefenseOption(
            participant=CM, trigger=MITIGATION, source=Availability.PUBLISHED
        )
    assert machine_of(fresh) is Machine.DEFENSE


def test_only_a_coordinator_role_may_publish_a_defense() -> None:
    none = Availability.NONE
    assert defense_options(CM, (CVDRole.VENDOR,), none, none) == ()
    assert [
        o.trigger
        for o in defense_options(CM, (CVDRole.CASE_OWNER,), none, none)
    ] == [MITIGATION, DETECTION]


# -- the hindsight marks grade the first publication -------------------


@pytest.mark.spec("SHD-09-032")
@pytest.mark.parametrize("trigger", [MITIGATION, DETECTION])
def test_a_first_publication_is_graded_against_the_options_before_it(
    trigger: DefenseTrigger, tmp_path: Path
) -> None:
    """The entry that records the first published fact is graded goal by
    goal, by the option that publishes it, credited to the Case Manager its
    reference states as the publisher, and gains the desiderata its fact
    serves; it never makes the case public."""
    ledger = _vendor_case()
    at = _publish(ledger, trigger)
    line = _marks(ledger, tmp_path)[at]
    assert line.mark in set(VERDICT_MARKS.values())
    assert line.option == DefenseOption(
        participant=CM, trigger=trigger, source=Availability.NONE
    )
    assert line.goals is not None
    assert line.goals.gained
    record = _record(ledger)
    assert record.case is not None
    assert record.case.pxa is CS_pxa.pxa


@pytest.mark.spec("SHD-09-032")
@pytest.mark.parametrize("trigger", [MITIGATION, DETECTION])
def test_a_repeat_publication_grades_nothing(
    trigger: DefenseTrigger, tmp_path: Path
) -> None:
    """The history records each fact once, so a second public reference of
    the same kind changes no state: neutral, as a later P is."""
    ledger = _vendor_case()
    _publish(ledger, trigger, 1)
    again = _publish(ledger, trigger, 2)
    assert again not in recorded_defense_facts(ledger.history())
    line = _marks(ledger, tmp_path)[again]
    assert (line.mark, line.note, line.option) == (
        HindsightMark.NEUTRAL,
        NO_STATE_CHANGE,
        None,
    )


@pytest.mark.spec("SHD-09-017")
@pytest.mark.parametrize(
    ("tags", "visibility"),
    [
        (("mitigation",), "private"),
        (("mitigation", "signature"), "public_not_disclosing"),
    ],
    ids=["available only", "two publications at once"],
)
def test_a_defensive_change_no_one_option_makes_is_not_graded(
    tags: tuple[str, ...], visibility: str, tmp_path: Path
) -> None:
    """A mitigation made available only to the participants is no option,
    and one entry publishing both defenses is no single option."""
    ledger = _vendor_case()
    at = add_reference(
        ledger,
        case_reference(
            "urn:uuid:ref-x", *tags, visibility=visibility, publisher=CM
        ),
    )
    line = _marks(ledger, tmp_path)[at]
    assert (line.mark, line.note) == (
        HindsightMark.NOT_GRADED,
        NO_ADVISED_OPTION,
    )


@pytest.mark.spec("SHD-09-003")
@pytest.mark.parametrize(
    ("after", "machine"),
    [
        (_PUBLIC, Machine.PUBLIC),
        (_FIXED, Machine.FIX_PATH),
        (
            _state(register={_EMBARGO: EmbargoRegisterStatus.ACTIVE}),
            Machine.EMBARGO,
        ),
        (_ACCEPTED, Machine.REPORT),
    ],
    ids=["public", "fix-path", "embargo", "report"],
)
def test_the_defensive_facts_decide_only_after_every_other_machine(
    after: ReachedState, machine: Machine
) -> None:
    """A defensive fact recorded with a change to any other machine leaves
    that machine to decide; alone, the defensive facts decide."""
    facts = frozenset({K.MITIGATION_PUBLISHED})
    assert first_changed(_BEFORE, after, facts) is machine
    assert first_changed(_BEFORE, _BEFORE, facts) is Machine.DEFENSE
    assert first_changed(_BEFORE, _BEFORE) is None


@pytest.mark.spec("SHD-09-025")
def test_a_beating_publication_is_named_by_its_option(tmp_path: Path) -> None:
    """A deferral that a published defense beats names the coordinator's
    option of the standing record, beside its joint event."""
    ledger = _vendor_case()
    at = ledger.add_status(VENDOR, status("v-D", VENDOR, "DEFERRED", vf="Vf"))
    line = _marks(ledger, tmp_path)[at]
    assert line.goals is not None
    named = {b.event: b.option for b in line.goals.beaten_by}
    assert named["Mpub"] == DefenseOption(
        participant=CM, trigger=MITIGATION, source=Availability.NONE
    )
    assert named["Dtpub"] == DefenseOption(
        participant=CM, trigger=DETECTION, source=Availability.NONE
    )


@pytest.mark.spec("SHD-05-024")
def test_a_publication_the_joint_model_no_longer_holds_is_unscored() -> None:
    """Once the mitigation is published the joint model holds no step for
    it, so an option naming it from there says why it has no number."""
    ledger = _vendor_case()
    _publish(ledger, MITIGATION)
    record = _record(ledger)
    prefix = standing_prefix(record, ledger.history())
    assert prefix is not None
    stale = DefenseOption(
        participant=CM, trigger=MITIGATION, source=Availability.NONE
    )
    numbers = {v: n for n, v in enumerate(record.vendors, start=1)}
    with pytest.raises(NoJointStep, match="Mpub"):
        joint_step(prefix, numbers, stale)
    scored = scored_option(prefix, numbers, stale)
    assert scored.changes is None
    assert scored.unscored is not None


@pytest.mark.spec("SHD-09-032")
def test_a_publication_from_available_is_graded_by_that_option(
    tmp_path: Path,
) -> None:
    """A mitigation already available to the participants, then published:
    the step is the option that publishes it from available."""
    ledger = _vendor_case()
    add_reference(ledger, case_reference("urn:uuid:ref-m", "mitigation"))
    at = _publish(ledger, MITIGATION)
    assert recorded_defense_facts(ledger.history())[at] == {
        K.MITIGATION_PUBLISHED
    }
    line = _marks(ledger, tmp_path)[at]
    assert line.mark in set(VERDICT_MARKS.values())
    assert line.option == DefenseOption(
        participant=CM, trigger=MITIGATION, source=Availability.AVAILABLE
    )


@pytest.mark.spec("SHD-09-018")
def test_a_publication_in_an_ephemeral_state_is_listed_unscored(
    tmp_path: Path,
) -> None:
    """In pX the next event must be P (CSB-17-012), so the joint model
    offers no published defense: the option stays listed with the reason,
    and a publication there is not graded, saying why."""
    ledger = _vendor_case()
    publish(ledger, "pXa")
    record = _record(ledger)
    listed = [s for s in record.options if isinstance(s.option, DefenseOption)]
    assert listed
    assert all(s.changes is None and s.unscored for s in listed)
    at = _publish(ledger, MITIGATION)
    line = _marks(ledger, tmp_path)[at]
    (own,) = [
        s
        for s in listed
        if s.option.participant == CM and s.option.trigger is MITIGATION
    ]
    assert own.unscored is not None
    assert (line.mark, line.note, line.option) == (
        HindsightMark.NOT_GRADED,
        no_step(own.unscored),
        own.option,
    )


@pytest.mark.spec("SHD-09-010")
def test_a_fix_published_alone_changes_nothing_graded(tmp_path: Path) -> None:
    """A public patch after P records fix published, which is no option's
    fact, so its entry is neutral, as before any defense was graded."""
    ledger = _vendor_case()
    ledger.add_status(VENDOR, status("v-F", VENDOR, "ACCEPTED", vf="VF"))
    publish(ledger, "Pxa")
    at = add_reference(
        ledger,
        case_reference(
            "urn:uuid:ref-p", "patch", visibility="public_not_disclosing"
        ),
    )
    history = ledger.history()
    assert [
        e.log_index for e in history.of_kind(HistoryKind.FIX_PUBLISHED)
    ] == [at]
    assert at not in recorded_defense_facts(history)
    line = _marks(ledger, tmp_path)[at]
    assert (line.mark, line.note) == (HindsightMark.NEUTRAL, NO_STATE_CHANGE)


# -- the step is credited to the publisher its reference states --------


@pytest.mark.spec("SHD-09-032")
@pytest.mark.parametrize("trigger", [MITIGATION, DETECTION])
def test_a_first_publication_is_credited_to_its_stated_publisher(
    trigger: DefenseTrigger, tmp_path: Path
) -> None:
    """A vendor publishes a workaround and the CASE_MANAGER admits a
    reference naming it: the step is graded as the coordinator's option is,
    and named for the vendor, which case advice lists no such option for
    (CEH-04-035, #7331)."""
    ledger = _vendor_case()
    at = _publish(ledger, trigger, publisher=VENDOR)
    line = _marks(ledger, tmp_path)[at]

    assert line.mark in set(VERDICT_MARKS.values())
    assert line.option == DefenseOption(
        participant=VENDOR, trigger=trigger, source=Availability.NONE
    )
    assert _defenses_of(_record(_vendor_case()), VENDOR) == set()


@pytest.mark.spec("SHD-09-032")
def test_a_publishers_credit_scores_as_the_coordinators_option(
    tmp_path: Path,
) -> None:
    """A published defense is one joint step whoever makes it, so crediting
    the publisher changes no goal the mark lists."""
    by_cm, by_vendor = _vendor_case(), _vendor_case()
    at = _publish(by_cm, MITIGATION, publisher=CM)
    _publish(by_vendor, MITIGATION, publisher=VENDOR)

    (tmp_path / "cm").mkdir()
    (tmp_path / "vendor").mkdir()
    cm_line = _marks(by_cm, tmp_path / "cm")[at]
    vendor_line = _marks(by_vendor, tmp_path / "vendor")[at]

    assert vendor_line.mark is cm_line.mark
    assert vendor_line.goals == cm_line.goals


@pytest.mark.spec("SHD-09-032")
def test_a_publication_stating_no_publisher_is_not_graded(
    tmp_path: Path,
) -> None:
    """Only a malformed ledger holds a public mitigation with no publisher
    (CM-05-031); its step is not graded, and no publisher is inferred from
    the CASE_MANAGER that admitted it."""
    ledger = _vendor_case()
    at = add_reference(
        ledger,
        case_reference(
            "urn:uuid:ref-unstated",
            "mitigation",
            visibility="public_not_disclosing",
        ),
    )
    assert recorded_defense_publishers(ledger.history()) == {}

    line = _marks(ledger, tmp_path)[at]

    assert (line.mark, line.note, line.option) == (
        HindsightMark.NOT_GRADED,
        NO_STATED_PUBLISHER,
        None,
    )


def test_the_recorded_publisher_is_read_from_the_published_fact() -> None:
    ledger = _vendor_case()
    add_reference(ledger, case_reference("urn:uuid:ref-m", "mitigation"))
    at = _publish(ledger, DETECTION, publisher=VENDOR)

    assert recorded_defense_publishers(ledger.history()) == {at: VENDOR}
