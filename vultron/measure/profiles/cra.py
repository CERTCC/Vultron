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
"""The EU CRA Profile: the EU Cyber Resilience Act (CRA) as a benchmark
profile (ADR-0239, CEH-11).

:data:`CRA` is data: plain values that :class:`~.model.Profile` validates,
with no code of its own.  Each entry cites the CRA text it rests on, with
that text's legal force: a binding provision (an article or an annex), a
recital, or the Commission's guidance (C/2026/6013).  The entries draw on
the findings in ``notes/cra-cvd-duties.md`` (I-21 to I-56) and the rulings
recorded on #7226.

The CRA states no ordering of case events, so every ordering entry is the
profile's own reading of its text (``reading``).  The CRA's numbered
deadlines (24 hours, 72 hours, 14 days) run from the vendor's own awareness
and end at a report to an authority, neither of which a case holds, so each
is an entry with no verdict that names what is missing (CEH-11-007).  An
obligation the CRA states with no number, such as "without delay", is an
entry with no verdict too: the profile states no number its source does not
(CEH-11-010).  Annex I, Part II, point (4) sets no number either, but asks
whether a fixed vulnerability is published at all, which a case can show:
the fix published is in the case by its close (CEH-11-011).  The facts a
CRA obligation turns on that no case holds, such as the vendor being a
manufacturer, are each entry's assumptions (CEH-11-009).
"""

from __future__ import annotations

from vultron.measure.profiles.model import Profile

#: The issues that propose the case hold what the entries miss: each report
#: to an authority (#7271), and the facts a CRA obligation turns on (#7272).
_REPORTS = 7271
_PARTY_FACTS = 7272

_BINDING = "binding provision"
_RECITAL = "recital"
_GUIDANCE = "Commission guidance"


def _source(citation: str, legal_force: str) -> dict[str, str]:
    return {"citation": citation, "legal_force": legal_force}


_RECITAL_76 = [_source("Recital 76", _RECITAL)]

#: What every vendor entry assumes, and what the Annex I, Part II and
#: Article 13(8) entries add: the product is in scope and supported.
_MANUFACTURER = {
    "name": "the vendor is a manufacturer under the CRA",
    "proposal": _PARTY_FACTS,
}
_REPORTING_PARTY = {
    "name": (
        "the vendor is a manufacturer under the CRA, or an open-source "
        "software steward under Article 24(3)"
    ),
    "proposal": _PARTY_FACTS,
}
_ON_THE_MARKET = {
    "name": (
        "the product was placed on the market on or after 11 December "
        "2027, or substantially modified since (Article 69(2))"
    ),
    "proposal": _PARTY_FACTS,
}
_SUPPORTED = {
    "name": "the product is in its support period (Article 13(8))",
    "proposal": _PARTY_FACTS,
}
_REPORTING_STARTED = {
    "name": (
        "the vendor became aware of the active exploitation on or after 11 "
        "September 2026 (Article 71(2))"
    ),
}
_PRODUCT = [_MANUFACTURER, _ON_THE_MARKET, _SUPPORTED]
_REPORTING = [_REPORTING_PARTY, _REPORTING_STARTED]

#: The events the CRA's reporting obligations need that no case holds.
_AWARE = {
    "name": (
        "the vendor's own awareness that the vulnerability is actively "
        "exploited"
    ),
}
_FINAL_START = {
    "name": (
        "the later of the first fix or mitigation and the vendor's own "
        "awareness that the vulnerability is actively exploited"
    ),
}
_EARLY_WARNING = {
    "name": "an early warning to the coordinating CSIRT and ENISA",
    "proposal": _REPORTS,
}
_NOTIFICATION = {
    "name": "a vulnerability notification to the coordinating CSIRT and ENISA",
    "proposal": _REPORTS,
}
_FINAL_REPORT = {
    "name": "a final report to the coordinating CSIRT and ENISA",
    "proposal": _REPORTS,
}
_USERS_INFORMED = {"name": "a warning to the impacted users only"}

_AWARENESS_GUIDANCE = _source(
    "Commission guidance, paragraphs 213-214", _GUIDANCE
)


def _ordering(notation: str) -> dict[str, str]:
    return {"type": "ordering", "desideratum": notation}


CRA: Profile = Profile.model_validate(
    {
        "key": "cra",
        "title": "EU CRA Profile",
        "source": (
            "Regulation (EU) 2024/2847 (Cyber Resilience Act), OJ L 20.11.2024"
        ),
        "entries": [
            {
                "key": "fix-before-public",
                "summary": (
                    "The vendor's fix is ready before the public learns of "
                    "the vulnerability, so it can remedy the vulnerability "
                    "before its details are disclosed."
                ),
                "role": "vendor",
                "sources": _RECITAL_76,
                "reading": True,
                "check": _ordering(r"$\evF_i \prec \evP$"),
                "assumes": [_MANUFACTURER],
            },
            {
                "key": "vendor-before-public",
                "summary": (
                    "The vendor learns of the vulnerability before the "
                    "public does."
                ),
                "role": "vendor",
                "sources": _RECITAL_76,
                "reading": True,
                "check": _ordering(r"$\evV \prec \evP$"),
                "assumes": [_MANUFACTURER],
            },
            {
                "key": "deployed-before-public",
                "summary": (
                    "The fix is deployed before the public learns of the "
                    "vulnerability."
                ),
                "role": "vendor",
                "sources": _RECITAL_76,
                "reading": True,
                "check": _ordering(r"$\evD \prec \evP$"),
                "assumes": [_MANUFACTURER],
            },
            {
                "key": "accepted-before-fix",
                "summary": (
                    "The vendor accepts the report before its fix is ready: "
                    "its procedures process a reported vulnerability, then "
                    "remediate it."
                ),
                "role": "vendor",
                "sources": [_source("Article 13(8)", _BINDING)],
                "reading": True,
                "check": _ordering(r"$\evAc_i \prec \evF_i$"),
                "assumes": _PRODUCT,
            },
            {
                "key": "embargo-before-public",
                "summary": (
                    "An embargo starts before the public learns of the "
                    "vulnerability, so the vendor can diagnose and remedy "
                    "it before details are disclosed."
                ),
                "role": "vendor",
                "sources": _RECITAL_76,
                "reading": True,
                "check": _ordering(r"$\evE \prec \evP$"),
                "assumes": [_MANUFACTURER],
            },
            {
                "key": "embargo-ends-after-fix",
                "summary": (
                    "The vendor's fix is ready before an embargo ends on its "
                    "own terms, in a case whose embargo does."
                ),
                "role": "vendor",
                "sources": _RECITAL_76,
                "reading": True,
                "check": _ordering(r"$\evF_i \prec \evExOwn$"),
                "assumes": [_MANUFACTURER],
            },
            {
                "key": "embargo-ends-before-public",
                "summary": (
                    "An embargo ends on its own terms before the public "
                    "learns of the vulnerability."
                ),
                "role": "vendor",
                "sources": _RECITAL_76,
                "reading": True,
                "check": _ordering(r"$\evExOwn \prec \evP$"),
                "assumes": [_MANUFACTURER],
            },
            {
                "key": "publish-once-fixed",
                "summary": (
                    "Once a security update is available, the vendor "
                    "publicly discloses information about the fixed "
                    "vulnerability."
                ),
                "role": "vendor",
                "sources": [_source("Annex I, Part II, point (4)", _BINDING)],
                "reading": True,
                "check": {
                    "type": "presence_by_close",
                    "once": "F",
                    "then": "fix_published",
                },
                "assumes": _PRODUCT,
            },
            {
                "key": "fix-without-delay",
                "summary": (
                    "The vendor addresses and remediates the vulnerability "
                    "without delay."
                ),
                "role": "vendor",
                "sources": [_source("Annex I, Part II, point (2)", _BINDING)],
                "check": {
                    "type": "limit",
                    "start": "V",
                    "end": "F",
                    "clock": "claimed",
                },
                "assumes": _PRODUCT,
            },
            {
                "key": "disseminate-without-delay",
                "summary": (
                    "The vendor disseminates an available security update "
                    "without delay."
                ),
                "role": "vendor",
                "sources": [_source("Annex I, Part II, point (8)", _BINDING)],
                "reading": True,
                "check": {
                    "type": "limit",
                    "start": "F",
                    "end": "D",
                    "clock": "claimed",
                },
                "assumes": _PRODUCT,
            },
            {
                "key": "early-warning",
                "summary": (
                    "Within 24 hours of becoming aware that the "
                    "vulnerability is actively exploited, the vendor sends "
                    "an early warning."
                ),
                "role": "vendor",
                "sources": [
                    _source("Article 14(2)(a)", _BINDING),
                    _AWARENESS_GUIDANCE,
                ],
                "conditions": ["A"],
                "check": {
                    "type": "limit",
                    "start": _AWARE,
                    "end": _EARLY_WARNING,
                    "at_most": "PT24H",
                    "clock": "claimed",
                },
                "assumes": _REPORTING,
            },
            {
                "key": "vulnerability-notification",
                "summary": (
                    "Within 72 hours of becoming aware that the "
                    "vulnerability is actively exploited, the vendor sends "
                    "a vulnerability notification."
                ),
                "role": "vendor",
                "sources": [
                    _source("Article 14(2)(b)", _BINDING),
                    _AWARENESS_GUIDANCE,
                ],
                "conditions": ["A"],
                "check": {
                    "type": "limit",
                    "start": _AWARE,
                    "end": _NOTIFICATION,
                    "at_most": "PT72H",
                    "clock": "claimed",
                },
                "assumes": _REPORTING,
            },
            {
                "key": "final-report",
                "summary": (
                    "No later than 14 days after a corrective or mitigating "
                    "measure is available, the vendor sends a final report "
                    "on an actively exploited vulnerability."
                ),
                "role": "vendor",
                "sources": [
                    _source("Article 14(2)(c)", _BINDING),
                    _AWARENESS_GUIDANCE,
                ],
                "reading": True,
                "conditions": ["A"],
                "check": {
                    "type": "limit",
                    "start": _FINAL_START,
                    "end": _FINAL_REPORT,
                    "at_most": "P14D",
                    "clock": "claimed",
                },
                "assumes": _REPORTING,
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
                "sources": [
                    _source("Article 14(8)", _BINDING),
                    _source(
                        "Commission guidance, paragraphs 220-221", _GUIDANCE
                    ),
                ],
                "conditions": ["A"],
                "unrecorded": [_USERS_INFORMED],
                "assumes": _REPORTING,
            },
        ],
    }
)
"""The EU CRA Profile."""


__all__ = ["CRA"]
