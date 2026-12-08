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

"""Tests for the one apply function of embargo entries (#4713, ADR-0124).

A register step is applied from the act's own activity; each consent row is
its own entry.  The function checks the starting state, writes what the entry
carries, reads no clock and no store, and leaves its input as it was.
"""

import sys
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from test.support.act_clock import ACT_AT, NoClock
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make
from vultron.core.models._helpers import install_id_source, new_object_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_apply import (
    ConsentRowChange,
    ConsentRowVerb,
    EmbargoCaseFile,
    EmbargoChange,
    RegisterStep,
    RegisterStepKind,
    apply_embargo_change,
    case_file_is_past,
    change_is_in_place,
    changed_objects,
)
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_register import step as embargo_register_step
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.errors import VultronEntryRefusedError

CASE_ID = "https://example.org/cases/apply"
ALICE = "https://example.org/actors/alice"
BOB = "https://example.org/actors/bob"
_END = datetime(2027, 1, 1, tzinfo=UTC)

_S = EmbargoConsentState
_K = RegisterStepKind


def _embargo(n: int) -> EmbargoEvent:
    return make(
        EmbargoEvent,
        id_=f"{CASE_ID}/embargoes/{n}",
        context=CASE_ID,
        end_time=_END - timedelta(days=n),
        published=_END - timedelta(days=200),
        updated=_END - timedelta(days=200),
    )


E1, E2, E3 = _embargo(1), _embargo(2), _embargo(3)


def _case_file() -> EmbargoCaseFile:
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID,
        name="apply",
    )
    participants = {}
    for actor_id in (ALICE, BOB):
        record = make(
            CaseParticipant,
            id_=f"{CASE_ID}/participants/{actor_id.rsplit('/', 1)[-1]}",
            attributed_to=actor_id,
            context=CASE_ID,
        )
        case.actor_participant_index[actor_id] = record.id_
        participants[actor_id] = record
    return EmbargoCaseFile(case=case, participants=participants)


def _step(kind: RegisterStepKind, embargo: EmbargoEvent) -> RegisterStep:
    if kind == _K.PROPOSE:
        return RegisterStep(kind=kind, embargo=embargo)
    if kind == _K.TERMINATE:
        return RegisterStep(
            kind=kind,
            embargo=embargo.id_,
            termination=EmbargoTermination.other(),
        )
    if kind == _K.ACTIVATE:
        return RegisterStep(kind=kind, embargo=embargo.id_, start_time=ACT_AT)
    return RegisterStep(kind=kind, embargo=embargo.id_)


def _row(
    verb: ConsentRowVerb,
    actor_id: str,
    embargo: EmbargoEvent,
    state: EmbargoConsentState,
    rsvp_deadline: datetime | None = None,
) -> ConsentRowChange:
    return ConsentRowChange(
        verb=verb,
        row=EmbargoConsent(
            embargo_id=embargo.id_,
            state=state,
            attributed_to=actor_id,
            rsvp_deadline=rsvp_deadline,
        ),
    )


def _create(actor_id: str, embargo: EmbargoEvent) -> ConsentRowChange:
    return _row(ConsentRowVerb.CREATE, actor_id, embargo, _S.UNINVITED)


def _update(
    actor_id: str, embargo: EmbargoEvent, state: EmbargoConsentState
) -> ConsentRowChange:
    return _row(ConsentRowVerb.UPDATE, actor_id, embargo, state)


def _proposed(embargo: EmbargoEvent) -> list[EmbargoChange]:
    """A proposal's entries: the act, then one row entry per participant."""
    return [
        _step(_K.PROPOSE, embargo),
        _create(ALICE, embargo),
        _create(BOB, embargo),
    ]


def _apply_all(
    case_file: EmbargoCaseFile, changes: list[EmbargoChange]
) -> EmbargoCaseFile:
    for change in changes:
        case_file = apply_embargo_change(case_file, change)
    return case_file


def _entry(case_file: EmbargoCaseFile, embargo: EmbargoEvent) -> EmbargoEvent:
    entry = case_file.case.registered_embargo(embargo.id_)
    assert entry is not None
    return entry


def _statuses(case_file: EmbargoCaseFile) -> dict[str, EmbargoRegisterStatus]:
    return {e.id_: e.status for e in case_file.case.embargo_register}


def _dump(case_file: EmbargoCaseFile) -> dict:
    return {
        "case": case_file.case.model_dump(mode="json"),
        "participants": {
            a: p.model_dump(mode="json")
            for a, p in sorted(case_file.participants.items())
        },
    }


#: A negotiation exercising every register step and every row verb.
_LEDGER: list[EmbargoChange] = [
    *_proposed(E1),
    _update(ALICE, E1, _S.AGREED),
    _step(_K.ACTIVATE, E1),
    *_proposed(E2),
    *_proposed(E3),
    _row(
        ConsentRowVerb.UPDATE,
        BOB,
        E2,
        _S.INVITED,
        rsvp_deadline=_END - timedelta(days=150),
    ),
    _step(_K.REJECT, E3),
    _step(_K.ACTIVATE, E2),
    _update(ALICE, E2, _S.AGREED),
    _step(_K.TERMINATE, E2),
]


class TestRegisterSteps:
    """The act's own activity carries the whole register step."""

    @pytest.mark.spec("EMB-18-006")
    def test_activate_supersedes_the_embargo_in_force(self) -> None:
        case_file = _apply_all(
            _case_file(),
            [*_proposed(E1), _step(_K.ACTIVATE, E1), *_proposed(E2)],
        )
        after = apply_embargo_change(case_file, _step(_K.ACTIVATE, E2))
        assert _statuses(after) == {
            E1.id_: EmbargoRegisterStatus.SUPERSEDED,
            E2.id_: EmbargoRegisterStatus.ACTIVE,
        }
        assert _entry(after, E2).replaces == E1.id_
        assert after.case.em_state == EM.ACTIVE

    def test_terminate_cancels_every_open_proposal(self) -> None:
        case_file = _apply_all(
            _case_file(),
            [
                *_proposed(E1),
                _step(_K.ACTIVATE, E1),
                *_proposed(E2),
                *_proposed(E3),
            ],
        )
        termination = EmbargoTermination.end_time_reached()
        after = apply_embargo_change(
            case_file,
            RegisterStep(
                kind=_K.TERMINATE, embargo=E1.id_, termination=termination
            ),
        )
        assert _statuses(after) == {
            E1.id_: EmbargoRegisterStatus.TERMINATED,
            E2.id_: EmbargoRegisterStatus.CANCELLED,
            E3.id_: EmbargoRegisterStatus.CANCELLED,
        }
        assert after.case.embargo_termination == termination
        assert after.case.em_state == EM.EXITED

    def test_reject_and_threat_cancel_close_one_proposal(self) -> None:
        case_file = _apply_all(_case_file(), [*_proposed(E1), *_proposed(E2)])
        after = _apply_all(
            case_file, [_step(_K.REJECT, E1), _step(_K.CANCEL, E2)]
        )
        assert _statuses(after) == {
            E1.id_: EmbargoRegisterStatus.REJECTED,
            E2.id_: EmbargoRegisterStatus.CANCELLED,
        }
        assert after.case.em_state == EM.NONE

    def test_a_proposal_carries_its_embargo_inline(self) -> None:
        after = apply_embargo_change(_case_file(), _step(_K.PROPOSE, E1))
        registered = _entry(after, E1)
        assert registered.with_register_state() == E1
        assert registered.status is EmbargoRegisterStatus.PROPOSED

    def test_terminate_ends_only_the_embargo_it_names(self) -> None:
        """Never "whatever is active locally" (#4294 AC-3)."""
        case_file = _apply_all(
            _case_file(), [*_proposed(E1), _step(_K.ACTIVATE, E1)]
        )
        with pytest.raises(VultronEntryRefusedError, match="in force"):
            apply_embargo_change(case_file, _step(_K.TERMINATE, E2))

    @pytest.mark.spec("EMB-18-006")
    def test_a_step_whose_em_move_is_not_a_transition_is_refused(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The EM check is part of the register step (ADR-0130, AC-2)."""
        case_file = _apply_all(_case_file(), _proposed(E1))
        before = _dump(case_file)
        monkeypatch.setattr(
            embargo_register_step, "is_em_transition", lambda *_: False
        )
        with pytest.raises(VultronEntryRefusedError, match="EM transition"):
            apply_embargo_change(case_file, _step(_K.ACTIVATE, E1))
        assert _dump(case_file) == before

    @pytest.mark.parametrize(
        ("kind", "field"),
        [(_K.TERMINATE, None), (_K.ACTIVATE, "termination")],
    )
    def test_the_termination_fits_the_kind(
        self, kind: RegisterStepKind, field: str | None
    ) -> None:
        termination = EmbargoTermination.other() if field else None
        with pytest.raises(ValueError, match="termination"):
            RegisterStep(kind=kind, embargo=E1.id_, termination=termination)

    @pytest.mark.parametrize(
        ("kind", "start"),
        [(_K.ACTIVATE, None), (_K.REJECT, ACT_AT), (_K.CANCEL, ACT_AT)],
    )
    def test_the_start_fits_the_kind(
        self, kind: RegisterStepKind, start: datetime | None
    ) -> None:
        """Only an activation states when the embargo starts (VP-05-003)."""
        with pytest.raises(ValueError, match="start time is required"):
            RegisterStep(kind=kind, embargo=E1.id_, start_time=start)

    @pytest.mark.spec("VP-05-003")
    def test_an_activation_starts_the_embargo_at_its_instant(self) -> None:
        accepted_at = ACT_AT + timedelta(days=1)
        after = _apply_all(
            _case_file(),
            [
                _step(_K.PROPOSE, E1),
                RegisterStep(
                    kind=_K.ACTIVATE, embargo=E1.id_, start_time=accepted_at
                ),
            ],
        )
        entry = after.case.registered_embargo(E1.id_)
        assert entry is not None
        assert entry.start_time == accepted_at

    def test_only_a_proposal_carries_the_embargo_object(self) -> None:
        with pytest.raises(ValueError, match="PROPOSE carries the embargo"):
            RegisterStep(kind=_K.ACTIVATE, embargo=E1)

    def test_a_proposal_must_carry_its_embargo_object(self) -> None:
        """A replica copies the proposed embargo; it never dereferences it."""
        with pytest.raises(ValueError, match="PROPOSE carries the embargo"):
            RegisterStep(kind=_K.PROPOSE, embargo=E1.id_)

    @pytest.mark.parametrize(
        "kind", [_K.PROPOSE, _K.ACTIVATE, _K.REJECT, _K.CANCEL]
    )
    def test_an_applied_step_is_in_place_and_an_unapplied_one_is_not(
        self, kind: RegisterStepKind
    ) -> None:
        proposed = _apply_all(_case_file(), [_step(_K.PROPOSE, E1)])
        before = proposed if kind != _K.PROPOSE else _case_file()
        step = _step(kind, E1)
        assert not change_is_in_place(before, step)
        assert change_is_in_place(apply_embargo_change(before, step), step)

    def test_a_terminate_is_in_place_only_with_its_own_termination(
        self,
    ) -> None:
        active = _apply_all(
            _case_file(), [_step(_K.PROPOSE, E1), _step(_K.ACTIVATE, E1)]
        )
        step = _step(_K.TERMINATE, E1)
        assert not change_is_in_place(active, step)
        ended = apply_embargo_change(active, step)
        assert change_is_in_place(ended, step)
        other = RegisterStep(
            kind=_K.TERMINATE,
            embargo=E1.id_,
            termination=EmbargoTermination.end_time_reached(),
        )
        assert not change_is_in_place(ended, other)

    @pytest.mark.spec("VP-05-003")
    def test_an_activation_is_in_place_only_at_the_start_it_sets(
        self,
    ) -> None:
        """An ACTIVE entry starting at another time disagrees with the step."""
        accepted_at = ACT_AT + timedelta(days=1)
        step = RegisterStep(
            kind=_K.ACTIVATE, embargo=E1.id_, start_time=accepted_at
        )
        active = _apply_all(_case_file(), [_step(_K.PROPOSE, E1), step])
        assert change_is_in_place(active, step)
        other = RegisterStep(
            kind=_K.ACTIVATE,
            embargo=E1.id_,
            start_time=accepted_at + timedelta(hours=1),
        )
        assert not change_is_in_place(active, other)


class TestConsentRows:
    """Each consent row is its own entry, checked against its starting state."""

    def _proposed_file(self) -> EmbargoCaseFile:
        return _apply_all(_case_file(), _proposed(E1))

    def test_a_created_row_is_stored_as_carried(self) -> None:
        case_file = apply_embargo_change(_case_file(), _step(_K.PROPOSE, E1))
        after = apply_embargo_change(case_file, _create(ALICE, E1))
        row = after.participants[ALICE].embargo_consents[0]
        assert row == _create(ALICE, E1).row
        assert row.id_ == EmbargoConsent.build_id(E1.id_, ALICE)
        assert after.participants[BOB] is case_file.participants[BOB]

    def test_an_updated_row_replaces_the_held_one(self) -> None:
        after = apply_embargo_change(
            self._proposed_file(), _update(BOB, E1, _S.DECLINED)
        )
        assert after.participants[BOB].consent_for(E1.id_) == _S.DECLINED

    def test_a_fresh_deadline_on_an_invited_row_is_an_update(self) -> None:
        first = _END - timedelta(days=100)
        later = _END - timedelta(days=90)
        case_file = apply_embargo_change(
            self._proposed_file(),
            _row(ConsentRowVerb.UPDATE, BOB, E1, _S.INVITED, first),
        )
        after = apply_embargo_change(
            case_file,
            _row(ConsentRowVerb.UPDATE, BOB, E1, _S.INVITED, later),
        )
        assert after.participants[BOB].rsvp_deadline_for(E1.id_) == later

    @pytest.mark.parametrize(
        ("change", "problem"),
        [
            (_create(ALICE, E1), "already holds a row"),
            (_update(ALICE, E1, _S.UNINVITED), "changes nothing"),
            (_update(ALICE, E1, _S.TIMED_OUT), "no consent transition"),
            (_update(ALICE, E2, _S.AGREED), "no register entry"),
            (
                _update("https://example.org/actors/eve", E1, _S.AGREED),
                "no participant record",
            ),
        ],
    )
    @pytest.mark.spec("CM-18-025")
    def test_a_row_that_does_not_start_where_the_entry_implies_is_refused(
        self, change: ConsentRowChange, problem: str
    ) -> None:
        case_file = self._proposed_file()
        before = _dump(case_file)
        with pytest.raises(VultronEntryRefusedError, match=problem):
            apply_embargo_change(case_file, change)
        assert _dump(case_file) == before

    def test_a_row_for_a_final_entry_is_frozen(self) -> None:
        case_file = apply_embargo_change(
            self._proposed_file(), _step(_K.REJECT, E1)
        )
        with pytest.raises(VultronEntryRefusedError, match="REJECTED"):
            apply_embargo_change(case_file, _update(ALICE, E1, _S.AGREED))

    def test_an_update_needs_a_held_row(self) -> None:
        case_file = apply_embargo_change(_case_file(), _step(_K.PROPOSE, E1))
        with pytest.raises(VultronEntryRefusedError, match="holds no row"):
            apply_embargo_change(case_file, _update(ALICE, E1, _S.AGREED))

    def test_a_row_change_names_its_participant(self) -> None:
        with pytest.raises(ValueError, match="names no participant"):
            ConsentRowChange(
                verb=ConsentRowVerb.UPDATE,
                row=EmbargoConsent(embargo_id=E1.id_, state=_S.AGREED),
            )

    def test_a_row_change_carries_the_derived_id(self) -> None:
        """Every node holds a row under the id its embargo and actor derive."""
        with pytest.raises(ValueError, match="not the id its embargo"):
            ConsentRowChange(
                verb=ConsentRowVerb.UPDATE,
                row=EmbargoConsent(
                    id_="urn:uuid:not-derived",
                    embargo_id=E1.id_,
                    state=_S.AGREED,
                    attributed_to=ALICE,
                ),
            )

    def test_a_held_row_equal_to_the_carried_one_is_in_place(self) -> None:
        proposed = self._proposed_file()
        agree = _update(ALICE, E1, _S.AGREED)
        assert change_is_in_place(proposed, _create(ALICE, E1))
        assert not change_is_in_place(proposed, agree)
        assert change_is_in_place(apply_embargo_change(proposed, agree), agree)
        assert not change_is_in_place(_case_file(), _create(ALICE, E1))


class TestRowAttribution:
    """A participant record stamps its actor on every row it holds."""

    def _record(self, rows: list[EmbargoConsent]) -> CaseParticipant:
        return make(
            CaseParticipant,
            id_=f"{CASE_ID}/participants/alice",
            attributed_to=ALICE,
            context=CASE_ID,
            embargo_consents=rows,
        )

    def test_an_unattributed_row_takes_the_records_actor_and_its_id(
        self,
    ) -> None:
        record = self._record(
            [EmbargoConsent(embargo_id=E1.id_, state=_S.UNINVITED)]
        )
        (row,) = record.embargo_consents
        assert row.attributed_to == ALICE
        assert row.id_ == EmbargoConsent.build_id(E1.id_, ALICE)

    def test_a_row_attributed_to_another_actor_is_refused(self) -> None:
        bobs = EmbargoConsent(
            embargo_id=E1.id_,
            state=_S.UNINVITED,
            attributed_to=BOB,
        )
        with pytest.raises(ValueError, match="attributed to"):
            self._record([bobs])
        record = self._record([])
        with pytest.raises(ValueError, match="attributed to"):
            record.embargo_consents = [bobs]

    def test_a_carried_id_is_kept(self) -> None:
        """A copy writes the id its entry carries (CM-23-016)."""
        row = EmbargoConsent(
            id_="urn:uuid:carried",
            embargo_id=E1.id_,
            state=_S.UNINVITED,
            attributed_to=ALICE,
        )
        assert row.id_ == "urn:uuid:carried"
        (held,) = self._record([row]).embargo_consents
        assert held.id_ == "urn:uuid:carried"


@pytest.mark.spec("CM-23-016")
@pytest.mark.spec("CLP-07-013")
def test_two_replicas_applying_one_ledger_hold_identical_case_files() -> None:
    """Every id and time in the result came from an entry."""
    seed = _case_file()
    first = _apply_all(seed, _LEDGER)
    second = _apply_all(seed, _LEDGER)
    assert first.case is not second.case
    assert _dump(first) == _dump(second)
    assert first.case.em_state == EM.EXITED


def test_applying_an_entry_leaves_its_input_as_it_was() -> None:
    case_file = _case_file()
    before = _dump(case_file)
    after = _apply_all(case_file, _LEDGER)
    assert _dump(case_file) == before
    assert changed_objects(case_file, after) == [
        after.case,
        after.participants[ALICE],
        after.participants[BOB],
    ]


@pytest.mark.spec("CM-23-016")
def test_a_dropped_entry_refuses_the_next_and_is_never_patched_over() -> None:
    """AC-4: a replica missing one entry refuses the one after it.

    Without the owner's ``ACTIVATE`` of E1, no embargo is in force, so the
    ``TERMINATE`` that names E1 is refused.  Without the proposal's
    ``Create(EmbargoConsent)`` entries, the row a later ``Update`` changes was
    never created, so that ``Update`` is refused.  Neither is written.
    """
    ledger = [*_proposed(E1), _step(_K.ACTIVATE, E1), *_proposed(E2)]
    dropped = ledger.index(_step(_K.ACTIVATE, E1))
    replica = _apply_all(_case_file(), ledger[:dropped])
    replica = _apply_all(replica, ledger[dropped + 1 :])
    before = _dump(replica)
    with pytest.raises(VultronEntryRefusedError):
        apply_embargo_change(
            replica,
            RegisterStep(
                kind=_K.TERMINATE,
                embargo=E1.id_,
                termination=EmbargoTermination.other(),
            ),
        )
    assert _dump(replica) == before

    rows_dropped = _apply_all(_case_file(), [_step(_K.PROPOSE, E1)])
    with pytest.raises(VultronEntryRefusedError, match="holds no row"):
        apply_embargo_change(rows_dropped, _update(ALICE, E1, _S.AGREED))
    # A gap is never mistaken for a seed that is past the entry.
    assert not case_file_is_past(replica, _step(_K.TERMINATE, E1))
    assert not case_file_is_past(rows_dropped, _update(ALICE, E1, _S.AGREED))


@pytest.mark.spec("CM-23-016")
class TestASeedAheadOfTheEntry:
    """A replica seeded after an entry replays it over that seed (ADR-0114).

    Each entry the apply function refuses there is one the seed is already
    past; :func:`case_file_is_past` says so, and a gap stays a gap.
    """

    _HISTORY: list[EmbargoChange] = [
        *_proposed(E1),
        _update(ALICE, E1, _S.AGREED),
        _step(_K.ACTIVATE, E1),
        *_proposed(E2),
        _update(BOB, E2, _S.INVITED),
        _update(BOB, E2, _S.AGREED),
        _step(_K.ACTIVATE, E2),
    ]

    def test_every_entry_the_seed_refuses_is_one_it_is_past(self) -> None:
        seed = _apply_all(_case_file(), self._HISTORY)
        for change in self._HISTORY:
            if change_is_in_place(seed, change):
                continue
            with pytest.raises(VultronEntryRefusedError):
                apply_embargo_change(seed, change)
            assert case_file_is_past(seed, change), change

    def test_a_step_the_entry_has_not_reached_is_not_past(self) -> None:
        proposed = _apply_all(_case_file(), [_step(_K.PROPOSE, E1)])
        assert not case_file_is_past(proposed, _step(_K.ACTIVATE, E1))
        assert not case_file_is_past(_case_file(), _step(_K.PROPOSE, E1))

    def test_a_final_step_is_past_only_when_in_place(self) -> None:
        """Final statuses lead nowhere, so another final step is a conflict."""
        rejected = _apply_all(
            _case_file(), [_step(_K.PROPOSE, E1), _step(_K.REJECT, E1)]
        )
        assert not case_file_is_past(rejected, _step(_K.CANCEL, E1))

    def test_a_row_that_was_never_created_is_not_past(self) -> None:
        proposed = _apply_all(_case_file(), [_step(_K.PROPOSE, E1)])
        assert not case_file_is_past(proposed, _create(ALICE, E1))
        assert not case_file_is_past(proposed, _update(ALICE, E1, _S.AGREED))

    def test_a_row_no_later_state_explains_is_not_past(self) -> None:
        """``UNINVITED`` follows no consent move, so it is behind, not past."""
        proposed = _apply_all(_case_file(), _proposed(E1))
        assert not case_file_is_past(
            proposed, _update(ALICE, E1, _S.TIMED_OUT)
        )


@pytest.mark.spec("CM-23-044")
def test_the_apply_function_reads_no_clock_mints_no_id_and_reads_no_store(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AC-5: no clock, no minted id, and only the case file it is given.

    The function takes no store: its only inputs are the case file and the
    change.  Every core module's ``datetime`` reads the clock through
    ``datetime.now``, and every minted id goes through ``new_object_id``.  Both
    fail here: the clock through a refusing ``datetime``, and the minter
    through a refusing id source installed for the block (OID-01-011).
    """
    case_file = _case_file()
    patched = [
        name
        for name, module in list(sys.modules.items())
        if name.startswith("vultron.core")
        and getattr(module, "datetime", None) is datetime
    ]
    assert "vultron.core.models.case._construction" in patched
    for name in patched:
        monkeypatch.setattr(sys.modules[name], "datetime", NoClock)

    def _no_mint() -> uuid.UUID:
        raise AssertionError("the apply function minted an id")

    with install_id_source(_no_mint):
        with pytest.raises(AssertionError, match="minted an id"):
            new_object_id()  # the refusing source is the one the minter uses
        after = _apply_all(case_file, _LEDGER)
    assert after.case.em_state == EM.EXITED
