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
"""The EU Cyber Resilience Act (CRA) as a duty profile (ADR-0239, CEH-10).

:data:`CRA` is data: plain values that :class:`~.model.Profile` validates,
with no code of its own.  Each entry cites its CRA article, annex point or
recital, and draws on the findings in ``notes/cra-cvd-duties.md`` (I-21 to
I-56).

The entries the case's recorded events can judge are orderings.  The CRA's
numbered deadlines (24 hours, 72 hours, 14 days) all end at a report to an
authority, which no case records, so each is an entry with no verdict that
names its missing event (CEH-10-007).  A duty the CRA states with no number,
such as "without delay", has no limit entry: the profile states no number its
source does not (ADR-0239).
"""

from __future__ import annotations

from vultron.measure.profiles.model import Profile

#: The events the CRA's reporting duties need that no case records: the
#: reports to the authorities, a mitigation (the case records only a fix, F,
#: so not when the first measure of either kind was available), and a
#: warning that reaches some users only.
_EARLY_WARNING = "an early warning to the coordinating CSIRT and ENISA"
_NOTIFICATION = (
    "a vulnerability notification to the coordinating CSIRT and ENISA"
)
_FINAL_REPORT = "a final report to the coordinating CSIRT and ENISA"
_MEASURE_AVAILABLE = "the first availability of a fix or a mitigation"
_USERS_INFORMED = "a warning to the impacted users only"

CRA: Profile = Profile.model_validate(
    {
        "key": "cra",
        "title": "EU Cyber Resilience Act",
        "source": (
            "Regulation (EU) 2024/2847 (Cyber Resilience Act), OJ L 20.11.2024"
        ),
        "entries": [
            {
                "key": "fix-before-public",
                "summary": (
                    "The vendor's fix is ready before the public learns of "
                    "the vulnerability: it discloses a fixed vulnerability "
                    "once its security update exists."
                ),
                "role": "vendor",
                "strength": "duty",
                "citation": "Annex I, Part II, point (4)",
                "check": {
                    "type": "ordering",
                    "desideratum": r"$\evF_i \prec \evP$",
                },
            },
            {
                "key": "accepted-before-fix",
                "summary": (
                    "The vendor accepts the report before its fix is ready: "
                    "its procedures process a reported vulnerability, then "
                    "remediate it."
                ),
                "role": "vendor",
                "strength": "duty",
                "citation": "Article 13(8)",
                "check": {
                    "type": "ordering",
                    "desideratum": r"$\evAc_i \prec \evF_i$",
                },
            },
            {
                "key": "embargo-before-public",
                "summary": (
                    "An embargo starts before the public learns of the "
                    "vulnerability, so the vendor can diagnose and remedy "
                    "it before details are disclosed."
                ),
                "role": "vendor",
                "strength": "expectation",
                "citation": "Recital 76",
                "check": {
                    "type": "ordering",
                    "desideratum": r"$\evE \prec \evP$",
                },
            },
            {
                "key": "embargo-ends-after-fix",
                "summary": (
                    "The vendor's fix is ready before an embargo ends on its "
                    "own terms, in a case whose embargo does."
                ),
                "role": "vendor",
                "strength": "expectation",
                "citation": "Recital 76",
                "check": {
                    "type": "ordering",
                    "desideratum": r"$\evF_i \prec \evExOwn$",
                },
            },
            {
                "key": "embargo-ends-before-public",
                "summary": (
                    "An embargo ends on its own terms before the public "
                    "learns of the vulnerability."
                ),
                "role": "vendor",
                "strength": "expectation",
                "citation": "Recital 76",
                "check": {
                    "type": "ordering",
                    "desideratum": r"$\evExOwn \prec \evP$",
                },
            },
            {
                "key": "early-warning",
                "summary": (
                    "Within 24 hours of becoming aware that the "
                    "vulnerability is actively exploited, the vendor sends "
                    "an early warning."
                ),
                "role": "vendor",
                "strength": "duty",
                "citation": "Article 14(2)(a)",
                "check": {
                    "type": "limit",
                    "start": "A",
                    "end": {"name": _EARLY_WARNING},
                    "at_most": "PT24H",
                    "clock": "claimed",
                },
            },
            {
                "key": "vulnerability-notification",
                "summary": (
                    "Within 72 hours of becoming aware that the "
                    "vulnerability is actively exploited, the vendor sends "
                    "a vulnerability notification."
                ),
                "role": "vendor",
                "strength": "duty",
                "citation": "Article 14(2)(b)",
                "check": {
                    "type": "limit",
                    "start": "A",
                    "end": {"name": _NOTIFICATION},
                    "at_most": "PT72H",
                    "clock": "claimed",
                },
            },
            {
                "key": "final-report",
                "summary": (
                    "No later than 14 days after a corrective or mitigating "
                    "measure is available, the vendor sends a final report "
                    "on an actively exploited vulnerability."
                ),
                "role": "vendor",
                "strength": "duty",
                "citation": "Article 14(2)(c)",
                "conditions": ["A"],
                "check": {
                    "type": "limit",
                    "start": {"name": _MEASURE_AVAILABLE},
                    "end": {"name": _FINAL_REPORT},
                    "at_most": "P14D",
                    "clock": "claimed",
                },
            },
            {
                "key": "inform-users",
                "summary": (
                    "After becoming aware that the vulnerability is "
                    "actively exploited, the vendor informs the impacted "
                    "users, and where appropriate all users, of it and of "
                    "the mitigations they can apply."
                ),
                "role": "vendor",
                "strength": "duty",
                "citation": "Article 14(8)",
                "conditions": ["A"],
                "unrecorded": [{"name": _USERS_INFORMED}],
            },
        ],
    }
)
"""The EU Cyber Resilience Act as a duty profile."""


__all__ = ["CRA"]
