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
"""The case advice for one case, as the case shadow tool shows it (ADR-0200).

:func:`case_advice` reads a :class:`~vultron.measure.standing.StandingRecord`
and puts each of its open options in a band, with its layer, its marks and its
negative parts by vendor.  The record it returns holds everything the page
shows: the bands in page order, a named colour map for each shaded band, the
help text and the note on negative shifts, so the page can render it without
recomputing anything (#6369, AC-5 as reworded for Epic #6367).

An *open option* is an allowed option that is a step of the case's joint model,
so it has an outcome shift for each vendor.  The bands, layers and marks come
from :mod:`vultron.measure.advice.bands`; the shifts are the standing
record's changes in expected outcome summed into each vendor's scope
(:func:`~vultron.measure.advice.shifts.scope_shift`).  Every other allowed
option is listed as :class:`UnbandedOption`, with the reason it has no band.

The advice writes nothing: no option it weighs is written to a ledger or a
store (CEH-01-002).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from enum import StrEnum
from fractions import Fraction

from pydantic import BaseModel, ConfigDict, computed_field, model_validator

from vultron.enums.roles import CVDRole
from vultron.measure.advice.bands import (
    BAND_ORDER,
    Band,
    OptionAdvice,
    Part,
    advise,
    band as band_of,
    dominates,
    harms as harms_of,
)
from vultron.measure.advice.shifts import (
    CHANCE_EVENTS,
    ScopeParts,
    ScopeShift,
    scope_shift,
)
from vultron.measure.baselines import (
    EventKind,
    VendorDesideratum,
    desideratum_by_notation,
)
from vultron.measure.standing import (
    CSOption,
    EMOption,
    RMOption,
    ScoredOption,
    StandingGap,
    StandingRecord,
)
from vultron.primitives import NonEmptyString

type AllowedOption = RMOption | CSOption | EMOption

COORDINATOR_ROLES: frozenset[CVDRole] = frozenset(
    {CVDRole.CASE_OWNER, CVDRole.CASE_MANAGER}
)
"""The roles whose options are "yours" to the analyst: the coordinator's."""

HELP_TEXT = (
    "Prefer the harm-free band; inside a band, options at the 'better' end"
    " are dominated by no other option."
)
"""The page's advice on reading the bands and their legends (SHD-03-004)."""

HARM_NOTE = (
    "A negative shift means worse than the chance value, not a broken"
    " desideratum."
)
"""What a negative part means (ADR-0200)."""

DOMINATED_BY_HARM_FREE = (
    "A harm-free option does at least as well on every vendor's end"
    " desiderata."
)
"""Why a trade-off option that a harm-free option dominates is not top."""

KEEPS_EVERY_STATE = (
    "It keeps every state, so it shifts no outcome: it is advice, not a step."
)
"""Why an option that keeps every state has no band."""

CHANCE_EVENT = (
    "No participant chooses this event; the chance value already counts it."
)
"""Why a public exploit or observed attacks has no band."""


class ColourMap(StrEnum):
    """A named sequential colour map, perceptually uniform and colour-blind
    safe, from matplotlib.

    Each map runs from dark at its low end to light at its high end; the
    page puts layer 1 at the low, dark end.
    """

    VIRIDIS = "viridis"
    CIVIDIS = "cividis"


BAND_COLOUR_MAPS: Mapping[Band, ColourMap] = {
    Band.HARM_FREE: ColourMap.VIRIDIS,
    Band.TRADE_OFF: ColourMap.CIVIDIS,
}
"""The colour map that shades each band's layers.  The unhelpful band has
none: it is not shaded."""


class VendorShift(BaseModel):
    """One vendor's end part and embargo part of an option's outcome shift.

    Fields:
        vendor: The vendor whose scope the parts sum.
        end: The weighted change in the vendor's end desiderata.
        embargo: The weighted change in the vendor's embargo desiderata.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    vendor: NonEmptyString
    end: Fraction
    embargo: Fraction


class VendorHarm(BaseModel):
    """One negative part of an option's outcome shift, with its vendor.

    Fields:
        vendor: The vendor whose part it is.
        part: The end part or the embargo part.
        size: The part, below zero: how far the option leaves the vendor below
            the chance value.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    vendor: NonEmptyString
    part: Part
    size: Fraction

    @model_validator(mode="after")
    def _below_zero(self) -> VendorHarm:
        if self.size >= 0:
            raise ValueError(f"a harm is a negative part, not {self.size}")
        return self


class AdvisedOption(BaseModel):
    """One open option, as the page shows it in its band.

    Fields:
        option: The option, naming the participant who can make it.
        shift: Each vendor's end and embargo part, in the record's vendor
            order.
        band: The band its own shift sets.
        layer: Its depth in the dominance order over every open option, layer
            1 better; ``None`` in the unhelpful band, which is not shaded.
        top: A harm-free or trade-off option in layer 1; the page marks it
            with an icon.
        leading_among_yours: A coordinator's harm-free or trade-off option that
            none of the coordinator's other open options dominates.
        harms: Each negative end and embargo part, by vendor.
        dominated_by_harm_free: For a trade-off option that a harm-free option
            dominates, the message that says why it is not top.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    option: AllowedOption
    shift: tuple[VendorShift, ...]
    band: Band
    layer: int | None
    top: bool
    leading_among_yours: bool
    harms: tuple[VendorHarm, ...] = ()
    dominated_by_harm_free: NonEmptyString | None = None

    @model_validator(mode="after")
    def _marks_fit_the_band(self) -> AdvisedOption:
        problems: list[str] = []
        shaded = self.band is not Band.UNHELPFUL
        if shaded and (self.layer is None or self.layer < 1):
            problems.append(
                "a harm-free or trade-off option has a layer of 1 up"
            )
        if not shaded and self.layer is not None:
            problems.append("an unhelpful option has no layer")
        if self.top and (not shaded or self.layer != 1):
            problems.append("a top option is a shaded option in layer 1")
        if self.leading_among_yours and not shaded:
            problems.append("an unhelpful option is never leading among yours")
        if self.dominated_by_harm_free is not None and (
            self.band is not Band.TRADE_OFF or self.top
        ):
            problems.append(
                "only a trade-off option that is not top says a harm-free option"
                " dominates it"
            )
        problems.extend(self._agrees_with_its_shift())
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def _agrees_with_its_shift(self) -> list[str]:
        """The band and harms the shift sets, where they differ from the
        record's (:func:`.bands.band`, :func:`.bands.harms`)."""
        parts = tuple(ScopeParts(s.end, s.embargo) for s in self.shift)
        problems: list[str] = []
        if (found := band_of(parts)) is not self.band:
            problems.append(f"its shift puts it in the {found} band")
        vendors = [s.vendor for s in self.shift]
        expected = [
            (vendors[h.vendor - 1], h.part, h.size) for h in harms_of(parts)
        ]
        if [(h.vendor, h.part, h.size) for h in self.harms] != expected:
            problems.append("its harms are not its shift's negative parts")
        return problems


class UnbandedOption(BaseModel):
    """An allowed option that is not an open option, so it has no band.

    Fields:
        option: The option.
        reason: Why it has no outcome shift.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    option: AllowedOption
    reason: NonEmptyString


class BandAdvice(BaseModel):
    """One band, as the page shows it.

    Fields:
        band: The band.
        colour_map: The map that shades its options by layer; ``None`` for the
            unhelpful band.
        collapsed: Whether the page shows it as a closed group the analyst
            can open: only the unhelpful band.
        options: Its options, in no order of merit (ADR-0200).  Empty when
            no open option falls in it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    band: Band
    colour_map: ColourMap | None
    collapsed: bool
    options: tuple[AdvisedOption, ...] = ()

    @model_validator(mode="after")
    def _shaded_unless_unhelpful(self) -> BandAdvice:
        problems: list[str] = []
        unhelpful = self.band is Band.UNHELPFUL
        if (self.colour_map is None) != unhelpful:
            problems.append("only the unhelpful band has no colour map")
        if self.collapsed != unhelpful:
            problems.append("only the unhelpful band is collapsed")
        problems.extend(
            f"{m.option.name} is a {m.band} option, not a {self.band} one"
            for m in self.options
            if m.band is not self.band
        )
        if problems:
            raise ValueError("; ".join(problems))
        return self

    @classmethod
    def of(cls, band: Band, options: Sequence[AdvisedOption]) -> BandAdvice:
        """*band*, holding those of *options* that fall in it."""
        return cls(
            band=band,
            colour_map=BAND_COLOUR_MAPS.get(band),
            collapsed=band is Band.UNHELPFUL,
            options=tuple(m for m in options if m.band is band),
        )


class CaseAdvice(BaseModel):
    """The case advice for one case (ADR-0200), ready for the page.

    Fields:
        case_id: The case.
        end_confirmed: Whether the ledger proves nothing follows its last
            entry (:attr:`StandingRecord.end_confirmed`).
        gap: The holes that keep the ledger from a reading, or ``None``.  A
            record with a gap advises nothing.
        vendors: The vendors, one scope each, in the order each option's
            :attr:`AdvisedOption.shift` lists them.
        bands: The harm-free, trade-off and unhelpful bands, in that order;
            empty when *gap* is set.
        unbanded: Every allowed option that is not an open option, with why.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: NonEmptyString
    end_confirmed: bool
    gap: StandingGap | None = None
    vendors: tuple[NonEmptyString, ...] = ()
    bands: tuple[BandAdvice, ...] = ()
    unbanded: tuple[UnbandedOption, ...] = ()

    @computed_field
    @property
    def help_text(self) -> str:
        """The page's advice on reading the bands."""
        return HELP_TEXT

    @computed_field
    @property
    def harm_note(self) -> str:
        """What a negative shift means, for the page to say."""
        return HARM_NOTE

    @model_validator(mode="after")
    def _a_reading_or_its_gap(self) -> CaseAdvice:
        problems: list[str] = []
        if self.gap is not None and (
            self.vendors or self.bands or self.unbanded
        ):
            problems.append("advice over a ledger with a gap holds no reading")
        if self.gap is None and tuple(b.band for b in self.bands) != (
            BAND_ORDER
        ):
            problems.append(
                "the bands are harm-free, trade-off and unhelpful, in order"
            )
        vendors = set(self.vendors)
        if len(vendors) != len(self.vendors):
            problems.append("a vendor is listed more than once")
        problems.extend(
            f"{m.option.name} by {m.option.participant} has a shift for another"
            " set of vendors"
            for b in self.bands
            for m in b.options
            if tuple(s.vendor for s in m.shift) != self.vendors
        )
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def band(self, band: Band) -> BandAdvice:
        """The advice's *band*.

        Raises:
            KeyError: The advice holds no bands: its ledger has a gap.
        """
        for found in self.bands:
            if found.band is band:
                return found
        raise KeyError(f"advice for {self.case_id} holds no {band} band")

    @property
    def options(self) -> tuple[AdvisedOption, ...]:
        """Every open option, band by band."""
        return tuple(m for b in self.bands for m in b.options)


def _shift(scored: ScoredOption, numbers: Mapping[str, int]) -> ScopeShift:
    """*scored*'s changes summed into each vendor's scope.

    Raises:
        ValueError: A change names a desideratum or a vendor the case does
            not hold.
    """
    assert scored.changes is not None, "only a scored option has a shift"
    readings: dict[VendorDesideratum, Fraction] = {}
    for change in scored.changes:
        try:
            vendor = numbers[change.vendor]
            other = (
                None
                if change.other_vendor is None
                else numbers[change.other_vendor]
            )
        except KeyError as exc:
            raise ValueError(
                f"{exc.args[0]} is not a vendor of the case"
            ) from None
        key = VendorDesideratum(
            desideratum_by_notation(change.notation), vendor, other
        )
        readings[key] = change.change
    return scope_shift(readings, len(numbers))


def unbanded_reason(scored: ScoredOption) -> str | None:
    """Why *scored* is not an open option, so it has no band; ``None`` for an
    open option."""
    if scored.advice:
        return KEEPS_EVERY_STATE
    if scored.unscored is not None:
        return scored.unscored
    if is_chance_option(scored.option):
        return CHANCE_EVENT
    return None


def is_chance_option(option: AllowedOption) -> bool:
    """Whether *option* is an event that no participant chooses: a public
    exploit or observed attacks (:data:`.shifts.CHANCE_EVENTS`)."""
    return (
        isinstance(option, CSOption)
        and EventKind(option.event) in CHANCE_EVENTS
    )


def _coordinators(record: StandingRecord) -> frozenset[str]:
    return frozenset(
        p.participant
        for p in record.participants
        if COORDINATOR_ROLES.intersection(p.cvd_roles)
    )


def _advised(
    advice: OptionAdvice[int],
    option: AllowedOption,
    vendors: Sequence[str],
    dominated: bool,
) -> AdvisedOption:
    shaded = advice.band is not Band.UNHELPFUL
    return AdvisedOption(
        option=option,
        shift=tuple(
            VendorShift(vendor=v, end=p.end, embargo=p.embargo)
            for v, p in zip(vendors, advice.shift, strict=True)
        ),
        band=advice.band,
        layer=advice.layer if shaded else None,
        top=advice.top,
        leading_among_yours=advice.leading_among_yours,
        harms=tuple(
            VendorHarm(vendor=vendors[h.vendor - 1], part=h.part, size=h.size)
            for h in advice.harms
        ),
        dominated_by_harm_free=DOMINATED_BY_HARM_FREE if dominated else None,
    )


def case_advice(record: StandingRecord) -> CaseAdvice:
    """The case advice for the case *record* reads (ADR-0200).

    Args:
        record: Where the case stands
            (:func:`~vultron.measure.standing.case_standing`).

    Returns:
        Each open option in its band, with its layer, its marks and its
        negative parts by vendor, and every other allowed option with the
        reason it has no band.  A record with a gap yields only the gap.

    Raises:
        ValueError: An option's changes name a desideratum or a vendor the case
            does not hold.
    """
    if record.gap is not None:
        return CaseAdvice(
            case_id=record.case_id,
            end_confirmed=record.end_confirmed,
            gap=record.gap,
        )
    vendors = tuple(record.vendors)
    numbers = {vendor: n for n, vendor in enumerate(vendors, start=1)}
    unbanded: list[UnbandedOption] = []
    open_options: list[ScoredOption] = []
    for scored in record.options:
        reason = unbanded_reason(scored)
        if reason is None:
            open_options.append(scored)
        else:
            unbanded.append(
                UnbandedOption(option=scored.option, reason=reason)
            )
    shifts = {i: _shift(m, numbers) for i, m in enumerate(open_options)}
    coordinators = _coordinators(record)
    advice = advise(
        shifts, lambda i: open_options[i].option.participant in coordinators
    )
    harm_free = [
        s for i, s in shifts.items() if advice[i].band is Band.HARM_FREE
    ]
    options = [
        _advised(
            advice[i],
            scored.option,
            vendors,
            advice[i].band is Band.TRADE_OFF
            and any(dominates(s, shifts[i]) for s in harm_free),
        )
        for i, scored in enumerate(open_options)
    ]
    return CaseAdvice(
        case_id=record.case_id,
        end_confirmed=record.end_confirmed,
        vendors=vendors,
        bands=tuple(BandAdvice.of(band, options) for band in BAND_ORDER),
        unbanded=tuple(unbanded),
    )
