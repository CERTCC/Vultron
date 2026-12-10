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

"""The baseline tables, as Markdown, for the Measuring CVD pages.

The pages print these from ``markdown-exec`` blocks, so the published numbers
are always the ones this package computes, never a hand-copied table.
"""

from collections.abc import Iterable
from fractions import Fraction

from vultron.measure.baselines.catalog import Desideratum, Theme
from vultron.measure.baselines.consent import (
    REVISION_MODEL,
    SEATED_INVITEE_MODEL,
    STUB_INVITEE_MODEL,
    ConsentModel,
    WalkEvent,
    path_counts,
)
from vultron.measure.baselines.desiderata import CATALOG, baseline
from vultron.measure.baselines.events import Event, EventKind
from vultron.measure.baselines.implication_search import (
    NEAR_EQUAL_RATIO,
    implications,
)
from vultron.measure.baselines.joint import ONE_VENDOR_MODEL
from vultron.measure.baselines.report_2021 import (
    baseline_comparisons,
    report_2021_baselines,
)
from vultron.measure.baselines.walk import (
    ChanceModel,
    ChanceValues,
    OrderingQuery,
    WalkPrefix,
    model_size,
)

_SHORT_DENOMINATOR = 10_000


def _decimal(value: Fraction) -> str:
    return f"{float(value):.3f}"


def _exact(value: Fraction) -> str:
    """The fraction itself when it is short enough to read, else a dash."""
    if value.denominator == 1:
        return str(value.numerator)
    if value.denominator < _SHORT_DENOMINATOR:
        return f"{value.numerator}/{value.denominator}"
    return "—"


def markdown_table(
    header: Iterable[str], rows: Iterable[Iterable[str]]
) -> str:
    """A Markdown table of *rows* under *header*, ending in a newline."""
    head = list(header)
    lines = [
        "| " + " | ".join(head) + " |",
        "|" + "|".join("---" for _ in head) + "|",
    ]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines) + "\n"


def measured_over(desideratum: Desideratum) -> str:
    """What *desideratum* is measured over: its scope, or every case."""
    return desideratum.scope or "every case"


def by_theme() -> list[Desideratum]:
    """Every desideratum, by theme in :class:`Theme` order, then in catalog
    order: one list, whichever report first listed each one."""
    return [d for theme in Theme for d in CATALOG if d.theme is theme]


def baseline_table() -> str:
    """Every desideratum, by theme, with what it is measured over, the model
    its chance comes from, and its exact baseline in that model."""
    return markdown_table(
        ("Theme", "Desideratum", "Measured over", "Model", "$f_d$", "Exact"),
        (
            (
                d.theme.value,
                d.notation,
                measured_over(d),
                d.model.value,
                _decimal(baseline(d)),
                _exact(baseline(d)),
            )
            for d in by_theme()
        ),
    )


def original_baseline_table() -> str:
    """The twelve original desiderata with the exact baselines of the 2021
    report's six-event walk."""
    return markdown_table(
        ("Desideratum", "$f_d$", "Exact"),
        (
            (d.notation, _decimal(f), _exact(f))
            for d, f in report_2021_baselines().items()
        ),
    )


def baseline_comparison_table() -> str:
    """Each of the twelve original desiderata, in the 2021 report's order,
    with its 2021 baseline beside its current one and their ratio."""
    return markdown_table(
        (
            "Desideratum",
            "2021 $f_d$",
            "2021 exact",
            "Current $f_d$",
            "Current exact",
            "Current / 2021",
        ),
        (
            (
                c.desideratum.notation,
                _decimal(c.report_2021),
                _exact(c.report_2021),
                _decimal(c.current),
                _exact(c.current),
                _exact(c.ratio),
            )
            for c in baseline_comparisons()
        ),
    )


def implication_table() -> str:
    """Every implication pair, with both frequencies in one scope and the near-equal flag."""
    flag = f"{float(NEAR_EQUAL_RATIO):.0%}"
    return markdown_table(
        (
            "Stronger",
            "Weaker",
            "$f$ stronger",
            "$f$ weaker",
            "Share",
            f"Counts twice (share ≥ {flag})",
        ),
        (
            (
                i.stronger.notation,
                i.weaker.notation + (" (equivalent)" if i.equivalent else ""),
                _decimal(i.stronger_frequency),
                _decimal(i.weaker_frequency),
                _decimal(i.share),
                "**yes**" if i.counts_twice else "no",
            )
            for i in implications()
        ),
    )


#: The consent models of ``path_preference_chance.md``, each with its name.
_CONSENT_MODELS: tuple[tuple[str, ConsentModel], ...] = (
    ("Revisions split", REVISION_MODEL),
    ("Revisions split, seated invitee", SEATED_INVITEE_MODEL),
    ("Revisions split, invitee with a stub Invite", STUB_INVITEE_MODEL),
)


def _embargo_chance(model: ConsentModel) -> Fraction:
    """The chance that a walk on *model* starts an embargo."""
    started: OrderingQuery[WalkEvent] = OrderingQuery(
        (), frozenset({Event(EventKind.EMBARGO_START)})
    )
    values = ChanceValues(model, started)
    return values.reading(WalkPrefix(model.initial)).entered


def _size_cells[S, E](model: ChanceModel[S, E]) -> tuple[str, str, str]:
    size = model_size(model)
    return str(size.states), str(size.steps), str(size.largest_cycle)


def consent_model_table() -> str:
    """Each consent model's size, and the expected path counts it gives.

    The one-vendor model comes first, as the size each extension adds to.
    """
    dash = "—"
    rows = [
        (
            "One vendor (ADR-0182)",
            *_size_cells(ONE_VENDOR_MODEL),
            dash,
            dash,
            dash,
            dash,
            dash,
        )
    ]
    for name, model in _CONSENT_MODELS:
        counts = path_counts(model)
        share = counts.answered_share
        rows.append(
            (
                name,
                *_size_cells(model),
                _decimal(counts.answered) if counts.answered else dash,
                _decimal(counts.timed_out) if counts.timed_out else dash,
                dash if share is None else _exact(share),
                _exact(counts.revisions),
                _exact(counts.revisions / _embargo_chance(model)),
            )
        )
    return markdown_table(
        (
            "Model",
            "States",
            "Steps",
            "Largest cycle",
            "Answered",
            "Timed out",
            "Answered share",
            "Revisions",
            "Revisions, given an embargo",
        ),
        rows,
    )
