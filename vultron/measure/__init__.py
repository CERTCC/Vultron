"""The read-only measurement layer: CVD measures computed from a finished case's ledger.

Nothing in the protocol path imports this package (CEH-01-001), and nothing in
it writes to the DataLayer, a case ledger or any store (CEH-01-002); both
boundaries are architecture tests.  The package sits beside the demo layer, not
under it: the demo report tool imports its ledger reader from here, never the
reverse.

Layout (notes/case-event-history.md § "Reuse the One JSONL Walker"):

* :mod:`vultron.measure.ledger` — the tolerant case-ledger JSONL reader, its
  field-spelling helpers, the display-name resolver, and the complete-copy
  selection that every measure reads through (CEH-02).
* :mod:`vultron.measure.history` — the case event history derived from one
  case's ledger (CEH-03, CEH-04), and the ``vultron-case-history`` command.
* :mod:`vultron.measure.sequences` — one case-state sequence per vendor,
  projected from the event history and validated as a history prefix
  (CEH-05).
* :mod:`vultron.measure.baselines` — the exact chance baselines of the
  desiderata, from the indifference walk over the smallest model holding each
  (ADR-0182).  It reads only the state tables, never a ledger.
* :mod:`vultron.measure.scoring` — the desiderata score of a vendor's
  sequence, complete or not, through its valid completions; the extended
  desiderata, scored for each vendor in an end part and an embargo part;
  and a case's per-vendor scores with their median and spread (ADR-0182).
* :mod:`vultron.measure.standing` — where a case stands at its ledger's last
  entry: each participant's states, the desiderata each vendor's case has
  met, broken, left open, cannot know or cannot score, and the options the
  state machines allow from there (ADR-0190).
* :mod:`vultron.measure.advice` — case advice: each open option in a band by
  its outcome shifts (ADR-0200).
* :mod:`vultron.measure.action_rules` — the action rules over one vendor's
  RM, CS, EM and PEC states, authored and generated from case advice, and
  their comparison (ADR-0216).

A later layer that reads a ledger is a sibling subpackage that reads it
through :mod:`vultron.measure.ledger`.
"""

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
