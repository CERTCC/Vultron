#!/usr/bin/env python
"""
Provides tools for generating examples of Vultron ActivityStreams objects.

Used within the Vultron documentation to provide examples of Vultron ActivityStreams objects.

When run as a script, this module generates a set of example objects and writes them to
``docs/reference/examples/``.  Re-run this generator whenever a new example function is
added or an existing wire object changes shape so that the committed JSON files stay
in sync with the current vocabulary.

To regenerate from the repo root::

    uv run python vultron/wire/as2/vocab/examples/vocab_examples.py

The generator is deterministic: every id it derives and every timestamp it
stamps comes from a fixed name or from ``EXAMPLE_TIMESTAMP``, so two runs over
an unchanged tree write identical bytes and a change to one example rewrites
only that example's file (``_example_scope``, #5776).

The test ``test/architecture/test_vocab_examples_current.py`` fails when the
committed files drift from what this generator produces, in their file list or
in their values.
"""

#  Copyright (c) 2025-2026 Carnegie Mellon University and Contributors.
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

from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel

from vultron.wire.as2.vocab.examples._base import *  # noqa: F403  # CS-03-001
from vultron.wire.as2.vocab.examples._base import (  # noqa: F401
    _CASE_ACTOR,
    _COORDINATOR,
    ACTOR_FUNCS,
    _example_scope,
    case,
    case_actor,
    coordinator,
    finder,
    gen_report,
    json2md,
    obj_to_file,
    vendor,
)
from vultron.wire.as2.vocab.examples.actor import *  # noqa: F403  # CS-03-001
from vultron.wire.as2.vocab.examples.actor import (
    accept_actor_recommendation,
    accept_case_participant_offer,
    offer_case_participant,
    owner_invite_actor_to_case,
    recommend_actor,
    reject_actor_recommendation,
    reject_case_participant_offer,
)
from vultron.wire.as2.vocab.examples.case import *  # noqa: F403  # CS-03-001
from vultron.wire.as2.vocab.examples.case import (
    accept_case_ownership_transfer,
    accept_case_participant_role,
    add_case_reference_to_case,
    add_report_to_case,
    add_vulnerability_item_to_case,
    announce_case,
    close_case,
    create_case,
    defer_case,
    engage_case,
    forward_case_participant_role,
    offer_case_ownership_transfer,
    offer_case_participant_role,
    populated_case,
    propose_case_ownership_transfer,
    reengage_case,
    reject_case_ownership_transfer,
    reject_case_participant_role,
    undo_case_ownership_transfer,
    update_case,
)
from vultron.wire.as2.vocab.examples.case_proposal import *  # noqa: F403  # CS-03-001
from vultron.wire.as2.vocab.examples.case_proposal import (
    accept_case_proposal,
    create_case_proposal,
    reject_case_proposal,
)
from vultron.wire.as2.vocab.examples.content_offer import *  # noqa: F403  # CS-03-001
from vultron.wire.as2.vocab.examples.content_offer import (
    accept_case_reference_offer,
    accept_vulnerability_item_offer,
    accept_vulnerability_item_update_offer,
    offer_case_reference_to_case,
    offer_vulnerability_item_to_case,
    offer_vulnerability_item_update,
    reject_case_reference_offer,
    reject_vulnerability_item_offer,
    reject_vulnerability_item_update_offer,
    update_vulnerability_item,
)
from vultron.wire.as2.vocab.examples.embargo import *  # noqa: F403  # CS-03-001
from vultron.wire.as2.vocab.examples.embargo import (
    abandon_embargo_proposal,
    accept_embargo,
    accept_embargo_revision,
    activate_embargo,
    activate_embargo_revision,
    announce_embargo,
    announce_embargo_termination,
    create_embargo_consent,
    create_embargo_event,
    embargo_event,
    notify_embargo_termination,
    propose_embargo,
    propose_embargo_revision,
    reject_embargo,
    reject_embargo_proposal,
    reject_embargo_revision,
    reject_embargo_revision_proposal,
    relay_embargo_proposal,
    terminate_embargo,
    undo_embargo_invite,
    update_embargo_consent,
    withdraw_from_embargo,
)
from vultron.wire.as2.vocab.examples.fault import (
    create_processing_fault,
    refusal_notice,
)
from vultron.wire.as2.vocab.examples.note import *  # noqa: F403  # CS-03-001
from vultron.wire.as2.vocab.examples.note import (  # noqa: F401
    add_note_to_case,
    note,
    remove_note_from_case,
)
from vultron.wire.as2.vocab.examples.participant import *  # noqa: F403  # CS-03-001
from vultron.wire.as2.vocab.examples.participant import (  # noqa: F401
    accept_full_case_invite,
    accept_invite_to_case,
    add_participant_to_case,
    announce_participant_reinstatement,
    announce_participant_removal,
    case_participant,
    coordinator_participant,
    finder_participant,
    invite_to_case,
    invite_to_full_case,
    reinstate_participant_in_case,
    reject_full_case_invite,
    reject_invite_to_case,
    remove_participant_from_case,
    rm_invite_to_case,
    tentative_reject_full_case_invite,
    update_participant,
    vendor_participant,
)
from vultron.wire.as2.vocab.examples.product import *  # noqa: F403  # CS-03-001
from vultron.wire.as2.vocab.examples.product import (
    accept_product_offer,
    accept_product_update_offer,
    add_product_to_participant,
    offer_product_to_participant,
    offer_product_update,
    reject_product_offer,
    reject_product_update_offer,
    update_product,
)
from vultron.wire.as2.vocab.examples.product_status import *  # noqa: F403  # CS-03-001
from vultron.wire.as2.vocab.examples.product_status import (
    add_product_status_to_participant,
)
from vultron.wire.as2.vocab.examples.redacted import redacted_marker
from vultron.wire.as2.vocab.examples.report import *  # noqa: F403  # CS-03-001
from vultron.wire.as2.vocab.examples.report import (
    close_report,
    create_report,
    invalidate_report,
    read_report,
    submit_report,
    validate_report,
)
from vultron.wire.as2.vocab.examples.status import *  # noqa: F403  # CS-03-001
from vultron.wire.as2.vocab.examples.status import (
    add_attacks_observed_to_case,
    add_attacks_observed_to_participant,
    add_exploit_public_to_case,
    add_exploit_public_to_participant,
    add_fix_deployment_to_participant,
    add_fix_readiness_to_participant,
    add_public_awareness_to_case,
    add_public_awareness_to_participant,
    add_status_to_case,
    add_status_to_participant,
    add_vendor_awareness_to_participant,
    case_status,
    participant_status,
)
from vultron.wire.as2.vocab.examples.sync import *  # noqa: F403  # CS-03-001
from vultron.wire.as2.vocab.examples.sync import (
    add_case_ledger_entry,
    read_case_ledger,
    reject_case_ledger_entry,
)

#: Every example the generator writes, in the order it writes them, as
#: ``(builder, filename)``.  A filename of ``None`` means the builder's own
#: name with a ``.json`` suffix, which is the usual case; the few entries that
#: name a file do so because the docs page refers to it under that name.
#:
#: One table rather than sixty copies of "build it, write it" (CS-22-001): a
#: new example is one row, and :func:`check_tables` refuses two rows that
#: would claim one filename — ``rm_invite_to_case`` and ``invite_to_case``
#: both wrote ``invite_to_case.json``, so the first of them was generated and
#: thrown away on every run.
EXAMPLES: tuple[tuple[Callable[[], BaseModel], str | None], ...] = (
    # the actors, and the report and case every other example refers to
    (finder, None),
    (vendor, None),
    (coordinator, None),
    (gen_report, "vulnerability_report.json"),
    # the report workflow
    (create_report, None),
    (submit_report, None),
    (read_report, None),
    (validate_report, None),
    (invalidate_report, None),
    (close_report, None),
    # the case workflow
    (create_case, None),
    (populated_case, None),
    (add_report_to_case, None),
    (engage_case, None),
    (close_case, None),
    (defer_case, None),
    (reengage_case, None),
    (update_case, None),
    (add_vulnerability_item_to_case, None),
    (add_case_reference_to_case, None),
    # participants' offers of case content (CM-34)
    (offer_vulnerability_item_to_case, None),
    (accept_vulnerability_item_offer, None),
    (reject_vulnerability_item_offer, None),
    (offer_case_reference_to_case, None),
    (accept_case_reference_offer, None),
    (reject_case_reference_offer, None),
    (offer_vulnerability_item_update, None),
    (accept_vulnerability_item_update_offer, None),
    (reject_vulnerability_item_update_offer, None),
    (update_vulnerability_item, None),
    # participants' offers of a vendor's products (CM-36)
    (offer_product_to_participant, None),
    (accept_product_offer, None),
    (reject_product_offer, None),
    (add_product_to_participant, None),
    (offer_product_update, None),
    (accept_product_update_offer, None),
    (reject_product_update_offer, None),
    (update_product, None),
    # an author's status of a vendor's product (CM-37)
    (add_product_status_to_participant, None),
    (add_note_to_case, None),
    (remove_note_from_case, None),
    # case ownership transfer
    (propose_case_ownership_transfer, None),
    (offer_case_ownership_transfer, None),
    (accept_case_ownership_transfer, None),
    (reject_case_ownership_transfer, None),
    (undo_case_ownership_transfer, None),
    # actor recommendation (the GI actor-suggestion handshake)
    (recommend_actor, None),
    (accept_actor_recommendation, None),
    (reject_actor_recommendation, None),
    (owner_invite_actor_to_case, None),
    (offer_case_participant, None),
    (accept_case_participant_offer, None),
    (reject_case_participant_offer, None),
    # participants and invitations
    (add_participant_to_case, None),
    (update_participant, None),
    (case_participant, None),
    (invite_to_case, None),
    (accept_invite_to_case, None),
    (reject_invite_to_case, None),
    (invite_to_full_case, None),
    (accept_full_case_invite, None),
    (tentative_reject_full_case_invite, None),
    (reject_full_case_invite, None),
    (remove_participant_from_case, None),
    (reinstate_participant_in_case, None),
    (announce_participant_removal, None),
    (announce_participant_reinstatement, None),
    # case and participant status
    (case_status, None),
    (add_status_to_case, None),
    (participant_status, None),
    (add_status_to_participant, None),
    # embargo lifecycle
    (embargo_event, None),
    (create_embargo_event, None),
    (propose_embargo, None),
    (relay_embargo_proposal, None),
    (accept_embargo, None),
    (reject_embargo, None),
    (reject_embargo_proposal, None),
    (abandon_embargo_proposal, None),
    (activate_embargo, None),
    (announce_embargo, None),
    (withdraw_from_embargo, None),
    (terminate_embargo, None),
    (undo_embargo_invite, None),
    (create_embargo_consent, None),
    (update_embargo_consent, None),
    (propose_embargo_revision, None),
    (accept_embargo_revision, None),
    (reject_embargo_revision, None),
    (reject_embargo_revision_proposal, None),
    (activate_embargo_revision, None),
    (notify_embargo_termination, None),
    (announce_embargo_termination, None),
    # case announcement (ANNOUNCE_VULNERABILITY_CASE — after Accept(Invite))
    (announce_case, None),
    # role delegation (ADR-0039) — distinct from the actor-suggestion handshake
    (offer_case_participant_role, None),
    (forward_case_participant_role, None),
    (accept_case_participant_role, None),
    (reject_case_participant_role, None),
    # case proposal (pre-case bootstrap, ADR-0023)
    (create_case_proposal, None),
    (accept_case_proposal, None),
    (reject_case_proposal, None),
    # ledger replication (SYNC substrate, ADR-0077)
    (add_case_ledger_entry, None),
    (reject_case_ledger_entry, None),
    (read_case_ledger, None),
    # one example per occasion (MSM-08-003, ADR-0128): each collapsed
    # occasion shows its own distinguishing value
    (add_vendor_awareness_to_participant, None),
    (add_fix_readiness_to_participant, None),
    (add_fix_deployment_to_participant, None),
    (add_public_awareness_to_participant, None),
    (add_exploit_public_to_participant, None),
    (add_attacks_observed_to_participant, None),
    (add_public_awareness_to_case, None),
    (add_exploit_public_to_case, None),
    (add_attacks_observed_to_case, None),
    # fault reporting
    (create_processing_fault, None),
    (refusal_notice, None),
    # the redaction marker a preview field may carry (ADR-0193)
    (redacted_marker, None),
)

#: The inline objects written as files of their own, as
#: ``(activity example, attribute, filename)``.  The docs show a case and a
#: participant record on their own pages, and each must be the very object the
#: activity carried, so it is read off that activity's one built instance —
#: :func:`build_examples` builds each row of :data:`EXAMPLES` once and these
#: rows read from the result, never from a second call.  Every builder named
#: here is therefore also a row of :data:`EXAMPLES`, which
#: :func:`check_tables` pins.
INLINE_OBJECTS: tuple[tuple[Callable[[], BaseModel], str, str], ...] = (
    (create_case, "object_", "vulnerability_case.json"),
    (offer_case_participant_role, "object_", "case_participant_role.json"),
    (add_case_ledger_entry, "object_", "case_ledger_entry.json"),
    (create_case_proposal, "object_", "case_proposal.json"),
)


def example_filename(
    builder: Callable[[], BaseModel], filename: str | None
) -> str:
    """The file a row of :data:`EXAMPLES` is written to."""
    return filename or f"{builder.__name__}.json"


def _all_filenames() -> list[str]:
    """Every file the tables write, in write order, repeats included."""
    names = [
        example_filename(builder, filename) for builder, filename in EXAMPLES
    ]
    names += [filename for _, _, filename in INLINE_OBJECTS]
    return names


def check_tables() -> None:
    """Refuse a table that would write one file twice, before any write.

    The defect this guards is the one #5776 found: ``rm_invite_to_case`` and
    ``invite_to_case`` both wrote ``invite_to_case.json``, so whichever ran
    first was generated and thrown away on every run, and no gate could see
    it — the generated *file set* stayed correct, so the currency check's
    file-set comparison passed.

    Also pins what :data:`INLINE_OBJECTS` rests on: each of its builders is a
    row of :data:`EXAMPLES`, so the inline object is read off that row's one
    built instance rather than from a second call.
    """
    names = _all_filenames()
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise ValueError(
            "two example rows write one file, so one of them would be "
            f"generated and overwritten: {repeated}"
        )
    scopes = [builder.__name__ for builder, _ in EXAMPLES]
    repeated_scopes = sorted(
        {scope for scope in scopes if scopes.count(scope) > 1}
    )
    if repeated_scopes:
        raise ValueError(
            "two example rows share an id scope, so their ids would "
            f"collide: {repeated_scopes}"
        )
    known = set(scopes)
    orphans = sorted(
        builder.__name__
        for builder, _, _ in INLINE_OBJECTS
        if builder.__name__ not in known
    )
    if orphans:
        raise ValueError(
            "an INLINE_OBJECTS row names a builder that EXAMPLES does not, "
            f"so its object cannot be read off a built activity: {orphans}"
        )


def _build(builder: Callable[[], BaseModel]) -> BaseModel:
    """Build one example inside an id scope named for it.

    Every id the example mints and every stamp it reads is derived from the
    builder's name, so two runs of the generator write the same bytes and a
    change to one example leaves the other files alone (#5776).
    """
    with _example_scope(builder.__name__):
        return builder()


def _inline_object(
    activity: BaseModel,
    builder: Callable[[], BaseModel],
    attribute: str,
    filename: str,
) -> BaseModel:
    """The object an :data:`INLINE_OBJECTS` row reads off its built activity."""
    inline = getattr(activity, attribute)
    if not isinstance(inline, BaseModel):
        raise TypeError(
            f"{builder.__name__}().{attribute} is not a model, so "
            f"{filename} cannot be written from it: {inline!r}"
        )
    return inline


def build_examples() -> dict[str, BaseModel]:
    """Every example to write, keyed by filename, built before anything is.

    Building first and writing after is what makes a regeneration
    all-or-nothing: a builder that raises leaves the committed tree as it
    was, instead of a tree half-rewritten at whichever row failed, where the
    currency check then reports the rows that did change rather than the
    cause.
    """
    check_tables()
    built: dict[str, BaseModel] = {}
    by_builder: dict[str, BaseModel] = {}
    for builder, filename in EXAMPLES:
        example = _build(builder)
        by_builder[builder.__name__] = example
        built[example_filename(builder, filename)] = example
    for builder, attribute, filename in INLINE_OBJECTS:
        built[filename] = _inline_object(
            by_builder[builder.__name__], builder, attribute, filename
        )
    return built


def example_names() -> list[str]:
    """The name of every committed example, in the order it is written.

    A name is the committed file's stem: ``create_case`` for
    ``docs/reference/examples/create_case.json``.  These are the names
    :func:`render_example` accepts.
    """
    return [name.removesuffix(".json") for name in _all_filenames()]


def build_example(name: str) -> BaseModel:
    """Build the one committed example named *name*, as the generator does.

    *name* is the committed file's stem (:func:`example_names`).  The example
    is built inside the id scope :func:`build_examples` builds it in, and an
    inline object is read off its activity the same way, so what this returns
    serializes to the committed file's bytes.

    Raises:
        ValueError: no committed example has that name.
    """
    check_tables()
    filename = f"{name}.json"
    for builder, row_filename in EXAMPLES:
        if example_filename(builder, row_filename) == filename:
            return _build(builder)
    for builder, attribute, row_filename in INLINE_OBJECTS:
        if row_filename == filename:
            return _inline_object(
                _build(builder), builder, attribute, filename
            )
    raise ValueError(
        f"no committed example is named {name!r}: a docs page renders only "
        "an example the generator writes to docs/reference/examples/ "
        "(see example_names())"
    )


def render_example(name: str) -> str:
    """The markdown a docs page shows for the committed example *name*.

    The one way a ``python exec`` block under ``docs/`` renders a vocab
    example (#5893).  A block that called a builder itself ran it outside
    the example id scope, so every id and stamp it showed was drawn afresh
    on each site build and disagreed with the committed
    ``docs/reference/examples/<name>.json``.  This builds the example the way
    the generator does (:func:`build_example`) and renders it with the text
    the generator writes, so the page and the artifact show one example.

    Raises:
        ValueError: no committed example has that name.
    """
    return json2md(build_example(name))


def main(outdir: str | Path | None = None) -> None:
    if outdir is None:
        outdir = Path(__file__).parents[5] / "docs" / "reference" / "examples"
    else:
        outdir = Path(outdir)
    print(f"Generating examples to: {outdir}")

    examples = build_examples()

    # ensure the output directory exists
    outdir.mkdir(parents=True, exist_ok=True)

    for filename, example in examples.items():
        obj_to_file(example, str(outdir / filename))


if __name__ == "__main__":
    main()
