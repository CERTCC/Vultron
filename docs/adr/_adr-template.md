---
# status: choose deliberately — this is the confidence signal agents read.
# See the decision tree in notes/specs-vs-adrs.md ("Choosing the ADR status value").
# Values: proposed | accepted | accepted-provisional | deprecated | rejected
#         | superseded by (link to new ADR)
# Record what stays invariant: never state a decision already known to become
# obsolete.
# Write rules in the present tense ("does not"), not as a commitment about the
# future ("never"), unless the decision is a permanent prohibition.
# Write the stable principle with room for a foreseeable change, and keep the
# current, changeable policy in the specs and notes that cite this ADR
# (notes/specs-vs-adrs.md "An ADR records what stays invariant").
# Cardinal rule (lint-enforced, MS-14): status and prose MUST agree. If the body
# says the design is provisional / "formed in sand" / expected to converge, use
# accepted-provisional, never accepted.
status: {proposed | accepted | accepted-provisional | deprecated | rejected | superseded by (link to new ADR)}
date: {YYYY-MM-DD the ADR was first written; never changed}
# Lifecycle fields (ADR-0120). created never changes. updated moves only on a
# material edit (editorial edits and annotations leave it alone). revision is an
# integer bumped by each material edit. A new ADR has created = updated = date
# and revision = 1.
# Epochs: `proposed` (edit in place freely) until the first test-verified
# dependent (a spec citing the ADR in adr: that has a test carrying its
# @pytest.mark.spec marker) or day 14 after updated; then `accepted-provisional` (ask the human: edit
# or supersede) to day 28; then `accepted` (supersede; one detail changed with
# the option intact is a dated Amendment quoting the replaced text). The PR that
# creates the first dependent flips the status. Status moves back only with a
# status_override the change adds or changes.
# Editorial edits and append-only annotations are allowed in any epoch without
# bumping updated.
created: {YYYY-MM-DD}
updated: {YYYY-MM-DD}
revision: 1
# status_override: {the reason a human set a status that disagrees with the epoch}
# All three lifecycle fields are required. The adr-lifecycle-check hook and its
# pull-request twin refuse: a material edit leaving status off its epoch, a
# status moved back or ahead of its epoch without a status_override the change
# adds or changes, a first test-verified dependent of a proposed ADR without the
# flip, a bump of updated past epoch 1 without status_override, and an epoch-3
# Decision Outcome or Considered Options edit without a dated Amendment heading.
# A status behind its epoch is reported on a schedule, never failed.
# adr-added-reference-check refuses a backticked path or code symbol an edit
# adds that resolves nowhere; opt out with
# lint_suppress: [phantom_symbol_ref] or [phantom_path_ref].
deciders: {list everyone involved in the decision}
consulted: {list everyone whose opinions are sought (typically subject-matter experts); and with whom there is a two-way communication}
informed: {list everyone who is kept up-to-date on progress; and with whom there is a one-way communication}
# Supersession links (MS-14-011, MS-14-027): each takes one ADR filename or a
# list. Record every link on both ADRs; the loader fails a one-sided pair
# (MS-14-028). A successor lists
# what it replaced in supersedes (whole ADR) or partially_supersedes (one
# decision inside a live ADR), and that ADR gets superseded_by or
# partially_superseded_by naming this one.
# supersedes: [{NNNN-retired-adr.md}]
# partially_supersedes: [{NNNN-partly-replaced-adr.md}]
# stakeholder_type: fixed. Every ADR is project working record: it declares
# [project-contributor] and never a level (DF-11-033).
stakeholder_type: [project-contributor]
---

# {short title of solved problem and solution}

## Context and Problem Statement

{Describe the context and problem statement, e.g., in free form using two to three sentences or in the form of an illustrative story.
 You may want to articulate the problem in form of a question and add links to collaboration boards or issue management systems.}

<!-- This is an optional element. Feel free to remove. -->
## Decision Drivers

- {decision driver 1, e.g., a force, facing concern, …}
- {decision driver 2, e.g., a force, facing concern, …}
- … <!-- numbers of drivers can vary -->

## Considered Options

- {title of option 1}
- {title of option 2}
- {title of option 3}
- … <!-- numbers of options can vary -->

## Decision Outcome

Chosen option: "{title of option 1}", because
{justification. e.g., only option, which meets k.o. criterion decision driver | which resolves force {force} | … | comes out best (see below)}.

<!-- This is an optional element. Feel free to remove. -->
### Consequences

- Good, because {positive consequence, e.g., improvement of one or more desired qualities, …}
- Bad, because {negative consequence, e.g., compromising one or more desired qualities, …}
- … <!-- numbers of consequences can vary -->

<!-- This is an optional element. Feel free to remove. -->
## Validation

{describe how the implementation of/compliance with the ADR is validated. E.g., by a review or an ArchUnit test}

<!-- This is an optional element. Feel free to remove. -->
## Pros and Cons of the Options

### {title of option 1}

<!-- This is an optional element. Feel free to remove. -->
{example | description | pointer to more information | …}

- Good, because {argument a}
- Good, because {argument b}
<!-- use "neutral" if the given argument weights neither for good nor bad -->
- Neutral, because {argument c}
- Bad, because {argument d}
- … <!-- numbers of pros and cons can vary -->

### {title of other option}

{example | description | pointer to more information | …}

- Good, because {argument a}
- Good, because {argument b}
- Neutral, because {argument c}
- Bad, because {argument d}
- …

<!-- This is an optional element. Feel free to remove. -->
## More Information

{You might want to provide additional evidence/confidence for the decision outcome here and/or
 document the team agreement on the decision and/or
 define when this decision when and how the decision should be realized and if/when it should be re-visited and/or
 how the decision is validated.
 Links to other decisions and resources might here appear as well.}

<!-- MS-11-010: If this decision generated recurring testable requirements, list
     the spec IDs here so traceability is bidirectional (ADR → spec and spec → ADR).
     Example: "Generated spec requirements: `architecture.yaml` ARCH-01 through ARCH-12."
     If this is a one-time structural choice with no per-change requirements, omit. -->
Generated spec requirements: {list spec IDs here, or remove this line if none}
