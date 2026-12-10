#!/usr/bin/env python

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

"""Public-state bases with evidence, for a test whose P, X or A claim must
be adopted (RSH-07-010).

A non-owner's claim that links no evidence is recorded but not adopted, so
a test that means an authorized adoption states a supported claim.  A test
of the evidence rule itself builds its bases by hand.
"""

from test.support.objects import make
from vultron.core.models.case_reference import (
    CVE_REFERENCE_TAG_RELS,
    CaseReference,
    CaseReferenceLink,
    CaseReferenceVisibility,
)
from vultron.core.models.embargo_termination import (
    ThreatSignal,
    threat_signals_of,
)
from vultron.core.models.public_state_basis import (
    SIGNALS_MADE_PUBLIC,
    MadePublicBy,
    PublicStateBasis,
)
from vultron.core.states.cs import CS_pxa

#: The CVE reference tag each signal's evidence carries.
_TAGS = {
    ThreatSignal.P: "media-coverage",
    ThreatSignal.X: "exploit",
    ThreatSignal.A: "third-party-advisory",
}


def evidence_for(
    signal: ThreatSignal, href: str | None = None
) -> CaseReference:
    """One public evidence reference for *signal*, linking *href* or a stand-in."""
    return make(
        CaseReference,
        url=CaseReferenceLink(
            href=href or f"https://news.example.org/{signal.lower()}",
            rel=[CVE_REFERENCE_TAG_RELS[_TAGS[signal]]],
        ),
        # A public exploit for the vul discloses it; an `exploit` reference
        # marked `public_not_disclosing` fails to construct (CM-34-015).
        visibility=(
            CaseReferenceVisibility.PUBLIC_DISCLOSING
            if signal is ThreatSignal.X
            else CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING
        ),
    )


def supported_bases(pxa: CS_pxa) -> list[PublicStateBasis]:
    """A basis linking evidence for each signal *pxa* raises."""
    return [
        PublicStateBasis(
            signal=signal,
            made_public_by=(
                MadePublicBy.OUTSIDE if signal in SIGNALS_MADE_PUBLIC else None
            ),
            evidence=[evidence_for(signal)],
        )
        for signal in threat_signals_of(pxa)
    ]


__all__ = ["evidence_for", "supported_bases"]
