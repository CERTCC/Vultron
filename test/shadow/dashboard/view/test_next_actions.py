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


"""One list of what a participant could do next: its options, then the
matching good practices (ADR-0235).

Spec: SHD-06-010, SHD-06-011, SHD-05-052.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from test.measure.history.builders import (
    OWNER as BUILT_OWNER,
    VENDOR as BUILT_VENDOR,
    VENDOR_2 as BUILT_VENDOR_2,
    two_vendors_ledger,
)
from vultron.measure.action_rules import (
    MatchStatus,
    case_positions,
    covered_rules,
    expectations,
    good_practices,
    matching_practices,
)
from vultron.measure.action_rules.premises import (
    EMBARGO_LOWERS_PUBLICATION,
    PREMISE_TEXT,
    asserted,
)
from vultron.measure.advice.options import is_chance_option
from vultron.measure.standing import (
    StandingGap,
    StandingRecord,
    case_standing,
)
from vultron.shadow.dashboard import view
from vultron.shadow.dashboard.view.next_actions import (
    GOOD_PRACTICE,
    OPTION,
    NextAction,
)

_NAMES = {BUILT_VENDOR: "Vendor One", BUILT_VENDOR_2: "Vendor Two"}


@pytest.fixture(scope="module")
def standing() -> StandingRecord:
    return case_standing(two_vendors_ledger().case_ledger())


def _own_options(record: StandingRecord, participant: str) -> list[object]:
    return [
        s.option
        for s in record.options
        if s.option.participant == participant
        and not is_chance_option(s.option)
    ]


@pytest.mark.spec("SHD-06-010")
@pytest.mark.spec("SHD-06-011")
def test_the_list_holds_every_option_then_the_matching_good_practices(
    standing: StandingRecord,
) -> None:
    """No good practice or expectation removes an option: every option the
    record allows the vendor, less chance events, comes first, in order."""
    entries = view.participant_next_actions(standing, BUILT_VENDOR)
    options = [e.option for e in entries if e.kind == OPTION]
    assert options == _own_options(standing, BUILT_VENDOR)
    assert options
    kinds = [e.kind for e in entries]
    assert kinds == sorted(kinds, key=lambda k: k != OPTION)
    (position,) = [
        p for p in case_positions(standing) if p.vendor == BUILT_VENDOR
    ]
    vendor = standing.for_participant(BUILT_VENDOR)
    assert vendor is not None
    practices = [e.practice for e in entries if e.kind == GOOD_PRACTICE]
    assert practices == list(matching_practices(position, vendor.cvd_roles))
    assert practices
    assert {e.vendor for e in entries if e.kind == GOOD_PRACTICE} == {
        BUILT_VENDOR
    }


@pytest.mark.spec("SHD-06-011")
def test_no_expectation_is_listed_and_no_rule_drops_an_option(
    standing: StandingRecord,
) -> None:
    """Even with the expectations passed as practices, the options stay."""
    (position,) = [
        p for p in case_positions(standing) if p.vendor == BUILT_VENDOR
    ]
    vendor = standing.for_participant(BUILT_VENDOR)
    assert vendor is not None
    assert any(
        e.pattern.match(position).status is MatchStatus.MATCHED
        and any(e.may_take(r) for r in vendor.cvd_roles)
        for e in expectations()
    ), "no expectation matches the vendor, so nothing would be left out"
    every = (*good_practices(), *expectations())
    with_all = view.participant_next_actions(standing, BUILT_VENDOR, every)
    listed = [e.practice for e in with_all if e.kind == GOOD_PRACTICE]
    assert not set(map(id, listed)) & set(map(id, expectations()))
    assert [e.option for e in with_all if e.kind == OPTION] == _own_options(
        standing, BUILT_VENDOR
    )


@pytest.mark.spec("SHD-06-010")
@pytest.mark.parametrize("participant", [BUILT_VENDOR, BUILT_OWNER])
def test_the_rules_the_desiderata_cover_change_no_next_actions(
    standing: StandingRecord, participant: str
) -> None:
    """The rules removed from the authored table because the desiderata
    already state them were expectations, so passing them back in as
    practices leaves each participant's list as it is (#7287)."""
    every = (*good_practices(), *(c.rule for c in covered_rules()))
    default = view.participant_next_actions(standing, participant)
    assert any(e.kind == GOOD_PRACTICE for e in default), (
        "no good practice is listed, so nothing could change"
    )
    assert view.participant_next_actions(standing, participant, every) == (
        default
    )


@pytest.mark.spec("SHD-06-010")
def test_a_non_vendor_reads_every_vendors_position(
    standing: StandingRecord,
) -> None:
    entries = view.participant_next_actions(standing, BUILT_OWNER)
    vendors = {e.vendor for e in entries if e.kind == GOOD_PRACTICE}
    assert vendors == {BUILT_VENDOR, BUILT_VENDOR_2}
    owner = standing.for_participant(BUILT_OWNER)
    assert owner is not None
    for entry in entries:
        if entry.practice is not None:
            assert any(entry.practice.may_take(r) for r in owner.cvd_roles)


def test_a_participant_the_record_does_not_hold_has_no_list(
    standing: StandingRecord,
) -> None:
    assert view.participant_next_actions(standing, "urn:nobody") == ()


def test_a_record_with_a_gap_gives_no_participant_a_list() -> None:
    gapped = StandingRecord(
        case_id="c",
        end_confirmed=False,
        gap=StandingGap(missing_log_indices=[1]),
    )
    assert view.participant_next_actions(gapped, BUILT_VENDOR) == ()


def test_next_actions_takes_only_good_practice_entries() -> None:
    entry = view.NextAction(
        kind=GOOD_PRACTICE, practice=good_practices()[0], vendor="v"
    )
    assert view.next_actions([], [entry]) == (entry,)
    with pytest.raises(ValueError, match="not one"):
        view.next_actions([], [entry.model_copy(update={"kind": OPTION})])


def test_an_entry_holds_exactly_what_its_kind_says() -> None:
    practice = good_practices()[0]
    with pytest.raises(ValidationError):
        view.NextAction(kind=OPTION, practice=practice, vendor="v")
    with pytest.raises(ValidationError):
        view.NextAction(kind=GOOD_PRACTICE, practice=practice)


@pytest.mark.spec("SHD-06-010")
def test_each_entry_reads_as_one_row(standing: StandingRecord) -> None:
    entries = view.participant_next_actions(standing, BUILT_VENDOR)
    rows = view.next_action_rows(entries, _NAMES)
    assert [r["Kind"] for r in rows] == [e.kind for e in entries]
    practice_rows = [r for r in rows if r["Kind"] == GOOD_PRACTICE]
    assert {r["Vendor"] for r in practice_rows} == {"Vendor One"}
    assert all(r["Why"] for r in rows)
    label = view.next_actions_label("Vendor One", entries)
    options = sum(e.kind == OPTION for e in entries)
    assert label.startswith(f"Vendor One ({options} option")


@pytest.mark.spec("SHD-05-052")
@pytest.mark.parametrize("participant", [BUILT_VENDOR, BUILT_OWNER])
def test_an_option_shows_what_its_expectations_take_as_given(
    standing: StandingRecord, participant: str
) -> None:
    """With no embargo, proposing one asserts ``D≺P`` under the embargo
    premise: the option entry carries it, and its row shows it taken as
    given with the premise in full words, never its key (ADR-0240).  No
    other option and no good practice carries an assertion."""
    entries = view.participant_next_actions(standing, participant)
    (propose,) = [
        e
        for e in entries
        if e.option is not None and e.option.name == "em.propose"
    ]
    assert propose.asserted == (asserted("D≺P", EMBARGO_LOWERS_PUBLICATION),)
    assert all(not e.asserted for e in entries if e is not propose), (
        "only the embargo proposal asserts a desideratum here"
    )
    (row,) = view.next_action_rows([propose], _NAMES)
    why = row["Why"]
    assert isinstance(why, str)
    assert why.startswith("NONE → PROPOSED; D≺P taken as given: ")
    assert PREMISE_TEXT[EMBARGO_LOWERS_PUBLICATION] in why
    assert EMBARGO_LOWERS_PUBLICATION.name not in why
    assert EMBARGO_LOWERS_PUBLICATION.value not in why


@pytest.mark.spec("SHD-05-052")
def test_a_good_practice_entry_carries_no_assertion(
    standing: StandingRecord,
) -> None:
    entries = view.participant_next_actions(standing, BUILT_VENDOR)
    practice = next(e for e in entries if e.kind == GOOD_PRACTICE)
    with pytest.raises(ValidationError, match="only an option entry"):
        NextAction(
            kind=GOOD_PRACTICE,
            practice=practice.practice,
            vendor=practice.vendor,
            asserted=(asserted("D≺P", EMBARGO_LOWERS_PUBLICATION),),
        )
