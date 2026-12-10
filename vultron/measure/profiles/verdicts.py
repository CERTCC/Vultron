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
"""The verdicts of a limit and of an ordering, from a signed margin, and of
a presence-by-close check, from where its events are in the log (ADR-0239, CEH-11).

The first two read the margin :func:`~vultron.measure.standing.event_margin` gives,
the signed interval from an entry's first event to its second, which the
interval query measures (CEH-07).  The interval query judges nothing; these
rules are the only place a margin meets a limit (CEH-07-010).
"""

from __future__ import annotations

from datetime import timedelta
from enum import StrEnum

from vultron.measure.history import IntervalOrder
from vultron.measure.profiles.model import LimitCheck
from vultron.measure.standing import DesideratumMargin, MarginForm


class Verdict(StrEnum):
    """What a case's recorded events say about one entry (ADR-0239).

    A verdict says the evidence is consistent with the entry or not; it
    never says a maker is compliant with the entry's source.
    """

    #: The recorded events satisfy it, and nothing recorded later changes
    #: that.
    MET = "met"
    #: The recorded events break it.
    MISSED = "missed"
    #: The recorded events do not decide it yet.
    OPEN = "open"
    #: It has no case to answer: its role is not held, a condition is not
    #: in the case, or a limit's start never happened (a close stops it
    #: from being recorded).
    DOES_NOT_APPLY = "does not apply"
    #: The case cannot say: an end is unobservable, a time is missing on the
    #: chosen clock, a close stopped the case recording before the limit
    #: decided it, or a case-level event cannot be credited to one of
    #: several participants of the entry's role.
    UNKNOWN = "unknown"


def limit_verdict(
    margin: DesideratumMargin, limit: LimitCheck, *, start_cut_off: bool
) -> Verdict:
    """*margin*, from *limit*'s start to its end, judged against *limit*
    (CEH-11-003).

    * Both events recorded: met when the signed margin is within both
      bounds, else missed.  An end recorded before the start gives a
      negative margin, which meets any upper bound and misses any lower one.
    * Only the start recorded: missed once the time since it is past the
      upper bound; met once it reaches a lower bound with no upper bound,
      since a later end only lengthens it; otherwise open, or unknown when
      a close stopped the end from being recorded.
    * The start not recorded: does not apply when *start_cut_off*, a close
      having stopped it from being recorded, else open, since a later start
      can still decide it.
    * An end unobservable, or without a time on the limit's clock: unknown.

    Raises:
        ValueError: *limit* has no bound, so its entry gives no verdict
            (CEH-11-010).
    """
    if not limit.bounded:
        raise ValueError("a limit with no bound gives no verdict")
    form = margin.form
    if form is MarginForm.UNKNOWN:
        return Verdict.UNKNOWN
    if form in (MarginForm.NOT_SEEN, MarginForm.AT_MOST):
        return Verdict.DOES_NOT_APPLY if start_cut_off else Verdict.OPEN
    length = _length(margin)
    if form is MarginForm.MARGIN:
        return Verdict.MET if limit.within(length) else Verdict.MISSED
    if limit.at_most is not None and length > limit.at_most:
        return Verdict.MISSED
    if limit.at_most is None and limit.within(length):
        return Verdict.MET
    return Verdict.OPEN if margin.close is None else Verdict.UNKNOWN


def ordering_verdict(
    margin: DesideratumMargin, *, after_cut_off: bool
) -> Verdict:
    """*margin*, of an ordering desideratum ``A ≺ B``, as a verdict
    (CEH-11-004).

    Read as every measure reads a desideratum, ``¬(B ≺ A)``: broken only
    when B occurs while A has not (CEH-10-001), with events of separate
    entries ordered by log index and one entry recording both a tie
    (CEH-10-003):

    * A before B, a tie, or A without B: met, since nothing later can
      break it;
    * B before A, or B without A: missed;
    * neither: met when *after_cut_off*, a close having stopped B from
      being recorded, else open, since a B before any A would break it;
    * an event is one the source cannot observe: unknown.
    """
    form = margin.form
    if form is MarginForm.UNKNOWN:
        return Verdict.UNKNOWN
    if form is MarginForm.NOT_SEEN:
        return Verdict.MET if after_cut_off else Verdict.OPEN
    if form is MarginForm.AT_LEAST:
        return Verdict.MET
    if form is MarginForm.AT_MOST:
        return Verdict.MISSED
    interval = margin.interval
    if interval is not None and interval.order is IntervalOrder.B_FIRST:
        return Verdict.MISSED
    return Verdict.MET


def presence_by_close_verdict(
    *,
    once_at: int | None,
    once_cut_off: bool,
    then_at: int | None,
    close_at: int | None,
    attributable: bool,
) -> Verdict:
    """A presence-by-close check's verdict from the log indices of its events
    (CEH-11-011).

    * *once* not recorded: does not apply when *once_cut_off*, a close
      having stopped it from being recorded, else open.
    * *then* is case-level and the case has several participants of the
      entry's role, so it names none of them (not *attributable*): unknown.
    * *then* recorded at or before the close that stops it, in either order
      with *once*: met.
    * Not recorded by that close: missed.
    * Neither, with no close yet: open.
    """
    if once_at is None:
        return Verdict.DOES_NOT_APPLY if once_cut_off else Verdict.OPEN
    if not attributable:
        return Verdict.UNKNOWN
    if then_at is not None and (close_at is None or then_at <= close_at):
        return Verdict.MET
    return Verdict.OPEN if close_at is None else Verdict.MISSED


def _length(margin: DesideratumMargin) -> timedelta:
    """*margin*'s length; a measured margin always has one."""
    if margin.length is None:  # pragma: no cover - its validator forces one
        raise ValueError(f"a {margin.form} margin has no length")
    return margin.length


__all__ = [
    "Verdict",
    "presence_by_close_verdict",
    "limit_verdict",
    "ordering_verdict",
]
