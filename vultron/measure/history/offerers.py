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
"""Who brought each case reference to the case (CEH-04-035).

A defensive fact names the participant that offered its reference: the
sender of the reference offer the CASE_MANAGER accepted (CM-34-004), or else
the reporter of the first status whose public-state evidence held it, which
the CASE_MANAGER lifts (CM-34-013).  The ledger records who brought a
reference, not who wrote the resource it links to.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field

from vultron.measure.history.public_state import PublicStateObservation
from vultron.measure.ledger import actor_uri


@dataclass
class ReferenceOfferers:
    """The sender of each reference offer the CASE_MANAGER accepted."""

    #: The latest accepted offer's sender, by reference id.
    accepted: dict[str, str] = field(default_factory=dict)

    def accept(self, offer: object) -> None:
        """Keep the sender of an accepted reference offer for the reference
        it carries (CM-34-004); an offer naming no sender or no reference
        id is not kept."""
        if not isinstance(offer, Mapping):
            return
        offerer = actor_uri(offer.get("actor"))
        add = offer.get("object")
        reference = add.get("object") if isinstance(add, Mapping) else None
        reference_id = actor_uri(reference)
        if offerer is not None and reference_id is not None:
            self.accepted[reference_id] = offerer

    def of(
        self,
        reference: object,
        observations: Iterable[PublicStateObservation],
        case_managers: Collection[str],
    ) -> str | None:
        """The participant that brought *reference* to the case.

        The sender of the latest offer of it the CASE_MANAGER accepted;
        else the reporter of the first of *observations* whose evidence
        holds it; else ``None``.  A CASE_MANAGER relaying a status is no
        offerer.
        """
        if not isinstance(reference, Mapping):
            return None
        reference_id = actor_uri(reference)
        if reference_id is None:
            return None
        offerer = self.accepted.get(reference_id)
        if offerer is not None:
            return offerer
        for observation in observations:
            basis = observation.basis
            reporter = observation.reporter
            if (
                basis is not None
                and reporter is not None
                and reporter not in case_managers
                and any(e.id_ == reference_id for e in basis.evidence)
            ):
                return reporter
        return None
