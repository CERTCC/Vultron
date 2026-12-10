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

"""The options open from where a case stands, and the desiderata the
case advice judges (#6450, ADR-0235)."""

import pytest

from test.measure.advice.cases import CASES
from vultron.measure.advice import CHANCE_EVENTS, open_options
from vultron.measure.advice.options import (
    DEFENSE_TRIGGER_EVENTS,
    OFFERED_DEFENSE_EVENTS,
    UNOFFERED_EVENTS,
    DefenseTrigger,
)
from vultron.measure.baselines import (
    CONTESTED,
    EXTENDED,
    OPTIONAL_EVENTS,
    ORIGINAL,
    Desideratum,
    Event,
    EventKind,
    Theme,
    scope_desiderata,
)
from vultron.measure.baselines.values import CasePrefix

_K = EventKind


def _named(notation: str) -> Desideratum:
    (found,) = [d for d in (*ORIGINAL, *EXTENDED) if d.notation == notation]
    return found


def test_a_scope_holds_every_theme_but_the_contested_and_repeated_ones() -> (
    None
):
    scope = set(scope_desiderata())
    assert set(ORIGINAL) <= scope
    assert {d.theme for d in scope} == set(Theme)
    awareness = {d for d in EXTENDED if d.theme is Theme.AWARENESS}
    assert awareness <= scope
    assert not CONTESTED & scope
    # F_i ≺ P is the twelve's F ≺ P for each vendor, already in the scope.
    assert _named(r"$\evF_i \prec \evP$") not in scope


def test_a_scope_counts_each_group_of_equivalent_desiderata_once() -> None:
    scope = set(scope_desiderata())
    assert _named(r"$\evE \prec \evP$") in scope
    assert _named(r"$\evExOwn \prec \evP$") in scope
    assert _named(r"$\evF_i \prec \evExOwn$") in scope
    for dropped in (
        r"$\evE \prec \evX$",
        r"$\evE \prec \evA$",
        r"$\evExOwn \prec \evX$",
        r"$\evExOwn \prec \evA$",
    ):
        assert _named(dropped) not in scope


def test_no_open_option_is_a_chance_event() -> None:
    for case in CASES:
        kinds = {m.event.kind for m in open_options(case.prefix)}
        assert not kinds & CHANCE_EVENTS
        assert _K.P in kinds


def _then(prefix: CasePrefix, kind: EventKind) -> CasePrefix:
    (step,) = [m for m in open_options(prefix) if m.event == Event(kind)]
    return prefix.then(step)


@pytest.mark.spec("SHD-05-024")
def test_publishing_a_mitigation_or_a_detection_is_an_open_option() -> None:
    """Each publication causes its own fact and is offered until that fact
    is published; the other defensive facts are no option (ADR-0228)."""
    for case in CASES:
        kinds = {m.event.kind for m in open_options(case.prefix)}
        assert kinds >= OFFERED_DEFENSE_EVENTS
        assert not kinds & (OPTIONAL_EVENTS - OFFERED_DEFENSE_EVENTS)
    prefix = CASES[0].prefix
    mitigated = _then(prefix, _K.MITIGATION_PUBLISHED)
    assert _K.MITIGATION in {e.kind for e in mitigated.history[-1]}
    after = {m.event.kind for m in open_options(mitigated)}
    assert _K.MITIGATION_PUBLISHED not in after
    assert _K.DETECTION_PUBLISHED in after
    assert _K.P in after


def test_each_defense_trigger_names_the_fact_it_publishes() -> None:
    assert set(DEFENSE_TRIGGER_EVENTS) == set(DefenseTrigger)
    assert set(DEFENSE_TRIGGER_EVENTS.values()) == OFFERED_DEFENSE_EVENTS
    assert (
        CHANCE_EVENTS
        | {
            _K.MITIGATION,
            _K.DETECTION,
            _K.FIX_PUBLISHED,
        }
        == UNOFFERED_EVENTS
    )
