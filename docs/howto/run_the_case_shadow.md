---
description: >
  Start the case shadow tool with one command, open its dashboard, and read
  where one case stands: each participant's states, the desiderata met or
  broken, and the options open from here.
stakeholder_type: [cvd-practitioner, platform-developer]
level: 200
page_type: how-to
subject: implementation
---

# How to Run the Case Shadow Tool

{% include-markdown "../includes/not_normative.md" %}

This guide shows you how to start the case shadow tool and read one case on its dashboard.
The case shadow tool is a read-only advisor: it reads one case through one case reader, shows where the case stands, and sends nothing to anyone.
It is for a Coordinated Vulnerability Disclosure (CVD) coordinator who wants Vultron's view of a case beside the system that holds the case.

---

## Prerequisites

- Docker with the Compose plugin, to run the tool as a container.
- Or a checkout of this repository with `uv`, to run the tool on your own machine.

---

## Step 1: Start the dashboard

From the `docker/` directory of the repository, create the `.env` file that Docker Compose reads, if you have not created it yet:

```bash
cp .env.example .env
```

The `.env` file names the Compose project, and the build stops with an error without it.
Then run:

```bash
docker compose up shadow
```

Then open <http://127.0.0.1:8501> in a browser on the same machine.
The service publishes its port on the loopback interface only, so no other machine on your network can open the page.
The container has no volume, so nothing it reads outlives it.
The tool holds a case only in memory, and it removes its temporary files when it stops, so it leaves no copy of a case on the host.

To run the tool without Docker, run `uv run vultron-shadow` from the repository root.
It listens on `127.0.0.1:8501`; `--port` changes the port.

To judge the goal "the embargo does not outlive public awareness, a public exploit or observed attacks" against an allowance other than the 24-hour default, set `VULTRON_SHADOW__OUTLIVE_ALLOWANCE` to an ISO 8601 duration, such as `PT48H` for 48 hours, before you start the tool.
The tool refuses a negative allowance and shows why on the page.

To judge a reasonable embargo extension by other shares than one-quarter and one, set `VULTRON_SHADOW__SMALL_EXTENSION_SHARE` and `VULTRON_SHADOW__EXTENSION_QUORUM_SHARE` before you start the tool.
Each is a fraction, such as `1/3` or `0.6`.
The tool refuses a negative small-extension share, and a quorum share that is zero or more than one, and shows why on the page.

The tool writes its log to standard error, at `INFO` and above; `--log-level DEBUG` adds a record for each ledger entry it reads.
A log record names the case, its activity and actor ids, and the case's tracker reference, such as its Vulnerability Information and Coordination Environment (VINCE) case URL.
The tool removes the case's content, such as a title, a description, or a contact name, from each log record.
It removes a whole value, or a whole line of a value, wherever a record quotes it.
You can share the log records to report a problem.

---

## Step 2: Choose a source

The **Source** menu at the side of the page sets where the tool reads a case from.
The page opens on **Recorded demo cases**.
Choose another source at any time; the tool does not restart.
When you choose another source, or type another node, the page drops the case you entered and its standing, so a case from one source never shows as if another source sent it.

| Source | What the tool reads |
|---|---|
| **Recorded demo cases** | Vultron case-ledger files, such as the committed demo recordings. |
| **VINCE** | Cases in VINCE, through its connector. See [Step 5](#step-5-read-a-case-from-vince). |
| **A running Vultron node** | A case's ledger on a running Vultron node, followed live. See [Read a case from a running Vultron node](#read-a-case-from-a-running-vultron-node). |

---

## Step 3: Read a recorded case

The recorded demo cases are Vultron case-ledger files: the JSON Lines files a Case Manager's case ledger is written to.
The Compose service reads the committed demo recordings under `ui/src/recordings/`, and the **Case** box lists them.
Pick one, such as `rcvv-embargo/case-actor.jsonl`.

To read your own ledger files, set `VULTRON_SHADOW__LEDGER_DIR` to the directory that holds them, and name a case by its file's path relative to that directory.
The tool opens no file outside that directory.
With `VULTRON_SHADOW__LEDGER_DIR` unset, as in a `uv run vultron-shadow` run, the tool reads only files under the directory you start it in, named by their path relative to it.

A Vultron ledger needs no translation, so its **Not translated**, **Inferred**, and **Not observable** panels are empty.

### Read a case from a running Vultron node

The tool can also read a case's ledger from a running Vultron node in prototype run mode.
Choose **A running Vultron node** in the **Source** menu, then fill in two fields:

| Field | Value |
|---|---|
| **Node API root** | The node's API root, such as `http://case-actor:7999/api/v2`. The tool refuses a URL that has a user name, a password, a query, or a fragment. |
| **Case Manager actor id** | The Case Manager on that node whose ledger the tool reads, such as `case-actor`. The tool refuses an id that names no actor. |

The tool fills in both fields from `VULTRON_SHADOW__NODE_URL` and `VULTRON_SHADOW__NODE_ACTOR_ID` when they are set, and you can type other values.
If the tool refuses a value, the menu shows why, and the tool sends no request.
Type the case's id on that node in the **Case** box.
The tool then follows the case live: the page shows the case's new standing each time the node adds an entry to the case's ledger.
The case narrative gains a line for that entry and keeps every line before it.
When you have picked an earlier point of the case, as Step 4 describes, a new entry adds its line and the scoreboard stays at the point you picked.
The tool sends the node only `GET` requests of the case's demo ledger event-stream endpoint.
When the connection drops, the tool connects again and asks only for the entries after the last one it received.
A node that is not in prototype run mode does not serve that endpoint, so the tool shows an error that names the node and the case.

If the node sends an entry that is not a valid ledger entry, the page shows an error that names the entry.
The page keeps the case's last accepted standing below the error.
When the node stops, or the tool cannot connect to it again, the page marks that standing as no longer live.

To follow a case on the demo stack, start the stack in `docker/docker-compose-multi-actor.yml` as `docker/README.md` describes.
Then start the tool with `docker compose up shadow`, choose **A running Vultron node**, and type `http://case-actor:7999/api/v2` and `case-actor`.
The `shadow` service joins the demo stack's network, so it reaches the Case Manager by its service name.
It still has no volume, and it still publishes its port on the loopback interface only.

---

## Step 4: Read the scoreboard

The page shows the case as it stands at its last ledger entry, unless you pick an earlier point, as the end of this step describes.

- The top row shows the case's embargo state and its public state: whether the public is aware, whether an exploit is public, and whether attacks are observed.
  Below it, each of the two states is marked on a small map of its state machine, so you can see where the case could go next.
- **Participants** lists each participant with its roles and its report state.
  For a Vendor, it also shows the [Vendor Fix Path](../reference/glossary.md#cs-model-details) (vendor aware, fix ready, fix deployed) and a count of the desiderata met (✅), broken (❌), and in play (⏳).
  The count also shows the desiderata that no longer apply (➖) when the case's path leaves them without a case to answer, those it cannot know (❔) when the source cannot observe an event, and those it cannot score (▫️) when the Vendor's case stands in no state of the chance model.
  For a Vendor with desiderata it cannot score, **Not scored because** names the rule of the chance model that the Vendor's case breaks.
  Below the table, one tab for each participant marks its report state and its vendor fix path on the maps of their state machines.
  Hover over a state or an arrow on a map to read it in words.
  When the source cannot observe an event, such as a fix being ready, the page reads it as unknown (❔) and marks every state the case could be in with a dashed border.
- **Desiderata** lists in words each [desideratum](../topics/measuring_cvd/what_makes_a_case_go_well.md#a-desideratum) that case advice weighs, with a status column and a margin column for each Vendor.
  These are the desiderata of every theme in the catalog of [What Makes a Case Go Well](../topics/measuring_cvd/what_makes_a_case_go_well.md#the-catalog), the twelve of the 2021 report among them.
  Each group of equivalent desiderata shows once, under its first: Embargo Start before Public Awareness also stands for Embargo Start before Exploit Public and before Attacks Observed.
  A desideratum that applies only on some paths shows as no longer applies (➖) when the case can no longer take such a path, unless its events have already met or broken it.
  The case score counts such a desideratum as met, even once its events have broken it.
  For example, Report Acceptance before Public Awareness applies only to a report that reaches Valid, so it no longer applies to a report that the Vendor closes before it reaches Valid, until public awareness breaks it.
  Every Vendor's fix before public awareness is each Vendor's Fix Ready before Public Awareness row.
  The table leaves out the contested desiderata, because case advice does not use them: every Vendor is aware before any fix is ready, and the four that put a fix before a mitigation or a detection.
  The margin column shows how long from the desideratum's first event to its second, by each ledger entry's commit stamp, as [Margins and Intervals](../topics/measuring_cvd/margins_and_intervals.md) defines the margin.
  A desideratum that orders several events before one event, such as the completion goal, shows the margin of the ordering that is closest to failing.
  The margin is positive when the first event came first and negative when the second did.
  When only one event is seen, the column shows a bound instead: at least (≥) the time since the first event, or at most (≤) minus the time since the second.
  Commit stamps can go back between two entries, so the sign follows the stamps: such a margin or bound is shown as it is, for example ≥ −1h.
  A bound runs to the commit stamp of the last entry that the page shows, or to the report close or case close that stopped the other event from being recorded, which the cell names.
  A dash (—) means that neither event is seen, and a question mark (?) means that the source cannot observe an event.
  A margin says how long, not whether that was good.
  At a picked narrative line, the margins are those of the case just after that entry.
  When the ledger records an exploit going public with no public awareness in that entry, the page reports a ledger error, and each margin over public awareness is marked "⚠️ expected entry missing".
  A ledger that Vultron writes always records public awareness with the exploit going public, so this happens only with data that another system wrote.
- **Case advice, goal by goal** judges each open option on each desideratum of the case, as [ADR-0235](../adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md) decides and [Case Advice](../topics/measuring_cvd/case_advice.md) explains.
  The **Whose options** picker chooses the whole case or one participant.
  The whole case lists every open option, so you can see whether the case needs you to act and who can still act.
  A participant lists only the options that it controls, so you can see how that participant can help the case.
  Every view judges the options on the desiderata of the whole case, so the picker changes only the options that the page lists.
  A Vendor is named by its participant, and the coordinator by each participant with the Case Owner or Case Manager role.
- The options come in four groups.
  **No harm** holds the options that meet or improve the odds of a desideratum, break none, and raise the risk to none.
  **Trade-offs** holds the options that gain on some desiderata and give up others.
  **Neutral** holds the options that leave every desideratum in its state and zone.
  **Beaten** holds the options that another open option beats, and each one names that option and the desiderata on which it does better.
  An option beats another when it is at least as good on every desideratum and better on one.
  The tool never adds the desiderata into one score, and never ranks the options by one.
- Open an option to see one row for each desideratum: its state, and its zone (likely, toss-up, or unlikely) and its mark against the chance value (=, +, −, ++, or −−) when it is in play.
  The rows start with the best state: met, then in play, then broken and no longer applies, then unknown and not scored.
  **Change** says whether the option meets, improves the odds of, raises the risk to, or breaks the desideratum.
  Meets and breaks are for good.
  Improves odds moves the desideratum to a higher likelihood zone, and raises risk moves it to a lower zone, toward broken; a later step can undo either.
  A rise or fall inside a zone shows only as its `+` or `−` mark, and **Change** is empty.
  Where the chance model cannot show an option's effect, **Change** says the option is taken as given to advance the desideratum and gives the premise in full words, as for an agreement to an embargo Invite.
  Above the rows, **Gives up** names what the option breaks, and then what it raises the risk to.
  A desideratum of only shared events, such as Public Awareness before Exploit Public, shows one row for each reading among the Vendors.
  When every Vendor reads it alike, the row is for every Vendor.
  Otherwise each row names the Vendors that share its reading, and **Vendors** says how many they are.
  Each embargo Invite of the case also has a row, **Invite Answered before Invite Timed Out**, with the embargo, for its invitee, a Reporter or a coordinator included.
  An answer, agree or decline, meets it, and a timeout at the deadline breaks it; while the Invite is open it is in play, a toss-up.
  Pick a Reporter to see its own answers and the Invite goals they meet.
  Tick **Show exact likelihoods** to add each in-play desideratum's likelihood and its chance value as exact fractions.
- **What has to go right** lists, for each desideratum that the option leaves in play, the events still needed and who must act.
  In the whole case, the list is sorted by who must act, and events that nobody chooses come last.
  In a participant's view, the list says whether each event is up to this participant, another participant, or nobody.
  Below the list, an entry asks another participant to take an action, with the desiderata at stake and for whom.
  An ask has no score.
- **Next actions** has one group for each participant, with its options and then the good practices that apply to it, as one list.
  A good practice is an authored action rule whose action changes no state that the chance model holds, such as monitoring for attacks, as [Recommended Action Rules for CVD](../topics/other_uses/action_rules.md#good-practices-and-expectations) describes.
  A good practice applies when its pattern matches a Vendor's position and its roles include one of the participant's roles.
  A Vendor's list reads its own position; any other participant's list reads every Vendor's position, and the **Vendor** column names the Vendor.
  The list leaves out the events that no participant chooses, such as an exploit going public, and a good practice that reads an event the source cannot observe.
  A participant with the Case Owner or Case Manager role also has publishing a mitigation and publishing a detection, as **Case advice, goal by goal** offers them, until the case has published that fact.
  A good practice never removes an option from the list.
  The **Why** cell of an option can say that a desideratum is taken as given, with its premise in full words, as [Expectations and Good Practices](../topics/measuring_cvd/expectations_and_good_practices.md#a-desideratum-taken-as-given) describes.
- **Terms-goal rules** lists, for each Vendor, the authored action rules that name the terms goal and match the Vendor's position, as [Recommended Action Rules for CVD](../topics/other_uses/action_rules.md) numbers them.
  Such a rule names an embargo decision, such as the Case Owner's rule to reject a proposed embargo.
  Each rule is judged on the terms mark of the decision it names made from the point you look at, read from the case's own dates, under **Option** and **Who**: an agreement (✅) when the mark is good, a rule disagreement (⚠️) when it is bad, and the mark in **Note**.
  A misplaced rule (⚠️) names an action whose option the state machines do not allow there, or that the rule's roles may not take.
  A warning above the table counts the flagged rows; neither the rule nor the mark is ground truth, so you judge which one is wrong.
- **Rules with no mark**, a closed group below the terms-goal rules, lists each such rule that has no terms mark, with the reason under **Why no mark**: the terms check gives its decision no mark, or that decision is not made from this point (➖ unscored rule), or the reading holds no dates to judge it by (❔ undecided).
  The other authored rules are good practices, under **Next actions**, and expectations, which [Expectations and Good Practices](../topics/measuring_cvd/expectations_and_good_practices.md) checks.
- **Path preferences** shows how the case reached where it stands, as the measures read it; the page works out none of it.
  **Embargo Invites** lists, for each participant, the embargo invitations it answered, those that timed out at their deadline, and those that the Case Owner's close timed out first.
  The answered ratio, for example 33% for one answered and two timed out, leaves out the invitations that the close timed out, because the participant still had time to answer them.
  **Embargo** says whether a negotiated embargo replaced the default embargo, how many times the embargo was revised, and the embargo duration over the time to the last fix, or why there is no such ratio.
  **Embargo against public signals** has one row for each of public awareness, a public exploit and observed attacks whose first report found an embargo in force.
  Each row shows the time from that report to the embargo's end, the time the embargo had left at the report, the share of that time used, and whether the goal "the embargo does not outlive the signal" is met.
  The **Allowance** column shows the allowance that the goal was judged against, which `VULTRON_SHADOW__OUTLIVE_ALLOWANCE` sets, so a changed setting changes the verdict where you can see why.
  **Report closures** has one row for each participant that closed its report, except the Case Owner and the Case Manager.
  Each row shows the participant's roles at the close, the ledger entry of the close, and whether the close met the completion goal.
  A close meets the goal when no event that the participant waits for came after it.
  The **Broken by** column names each such event, whose event it is, and its entry, for example a Vendor's fix that was ready after a Coordinator closed.
  [Handling and Completion](../topics/measuring_cvd/handling_and_completion.md) gives the events that each role waits for.
  **Embargo breaches** shows one breach for each embargo that public awareness or a public exploit reached while it was in force.
  Each breach lists every status's account of it side by side: who reported it, who they say made the information public, and the summary and evidence they gave.
  A breach belongs to the case, so the page counts no breach against a participant and picks no account over another.

A ledger with a missing entry shows the missing entry instead of a standing, because a measure over a history with a gap is wrong.

Below the scoreboard, **Case narrative** tells who did what, when, and which states it changed, with one line for each ledger entry in ledger order.
The tool reads each line from the ledger; nobody writes it by hand.

- **#** is the entry's log index.
- **Hindsight** marks every line: it grades the step the entry took against the case advice that was open just before it, as the table after this list shows.
- **Hindsight note** names the option the mark graded, and says why a line is bad, neutral, chance, or not graded.
- **Hindsight goals** judges the step goal by goal, for a line marked not beaten or beaten, as the paragraphs after the table describe.
- **Time** is the time the actor's activity claims, and **Committed** shows the Case Manager's commit stamp only where it differs.
- **Actor**, **Activity** and **Object** name who acted, the phrase for the entry's semantic type, and what the activity names.
- **State changes** lists each state the entry changed: a participant's report state (RM) and its fix path and deployment (VFD), and the case's embargo state (EM) and public state (PXA).
  A `?` in a VFD or PXA state is an event the source never records, which the page reads as unknown.
- **Notes**, when shown, says what the tool could not read in an entry.

| Mark | The step the entry took |
|---|---|
| ⭐ not beaten | An option that no option open just before the entry beats, desideratum by desideratum. |
| ⚠️ beaten | An option that some option open just before the entry beats. |
| 👎 bad | A deliberate publication by a participant bound by the embargo in force. |
| ➖ neutral | An option that keeps every state, such as a second embargo proposal, or an entry that changes no state, such as a note. |
| 🎲 chance | An event no participant of the case chose under an embargo it agreed to: an exploit made public, attacks observed, a public awareness that no participant says it caused on purpose, or a deliberate publication by a participant that had not agreed to the embargo in force. |
| 🔘 not graded | A state change the case advice does not grade: a change to a participant's consent to an embargo alone that is not its own answer to an open embargo Invite, such as the invitation itself; a change no single listed option makes, such as a mitigation made available only to the participants; an option the chance model holds no step for; an embargo change that leaves the embargo register with no EM state; or a change with no case advice open before it, at the case's first entry or after a gap in the ledger, such as a missing entry. |

The icons differ in shape, so you can read them without color.
A participant can say, in its own status, that it made the vul public itself, and whether it did so deliberately, unintentionally, or in a way it does not know.
The tool grades the entry that makes the case public by that statement only when it comes from the publisher's own status and says the publication was deliberate.
It reads the consent the publisher had given when it sent that status:

- If the publisher had agreed to the embargo in force, or to an earlier version that this embargo revises, the entry is 👎 bad, and its note says that the publisher published deliberately while an embargo it had agreed to was in force.
  The entry names the publisher's own publication option when the case advice lists one, and no option otherwise, as for a Reporter, which has no option in the case advice.
- If an embargo was in force that the publisher had not agreed to, the entry is 🎲 chance, and its note says that the publisher had not agreed to the embargo in force.
- If no embargo was in force, as after an embargo that ended on its own terms, the entry is graded by the case advice like any other step, but only by the publisher's own options.

Another participant's account of who published, a status another actor sent on the publisher's behalf, the status the Case Manager adopts, and a publication stated as unintentional or not known never grade the entry.
Another participant's option never names the publisher's step.
The embargo breaches in the path preferences show what each participant said, but one participant's account of another does not mark the other's step.

With no such statement, the ledger records that the public became aware of the vul, but not whether a participant published it or it leaked.
So the entry that makes the case public is 🎲, except after an embargo that ended on its own terms, at its end time or because a fix was ready or deployed.
That entry is graded as a participant's publication.
A public exploit always makes the public aware, so the entry where the public becomes aware after a public exploit, or together with one, is 🎲, whatever any participant states.
A later publication changes no state, so it is ➖ neutral.

The entry that records the case's first published mitigation or detection is graded like any other step, by the option that publishes it.
The line names the publisher that the reference states, such as the Vendor that published a workaround, even when the Case Owner or Case Manager is the one that lists the option in the case advice.
A publication is the same step whoever makes it, so its grade does not depend on who the publisher is.
An entry whose reference states no publisher is 🔘 not graded, and its note says so.
Publishing a mitigation or a detection never makes the case public.
A later publication of the same kind records no new fact, so it is ➖ neutral too.

**Hindsight goals** compares the step with every option that was open just before the entry, desideratum by desideratum, over every desideratum of the case.
The step is **not beaten** when no open option beats it, and **beaten** when one does.
An option beats the step when it is at least as good on every desideratum and better on one.
A step that is better on one desideratum and worse on another than some option is a trade-off with that option, so it is not beaten.
A beaten step names each option that beats it, with that option's state change on each desideratum where it does better.
Every beaten or not-beaten mark then lists what the step gained and lost, with the move and the state change of each desideratum, such as `meets: in play → met` or `improves odds: in play, unlikely → in play, toss-up`:

- **Gained**: the step met the desideratum (`meets`), or moved it to a higher likelihood zone (`improves odds`).
- **Lost**: the step broke the desideratum (`breaks`), or moved it to a lower likelihood zone (`raises risk`).

A step that gained some desiderata and lost others is a **trade**, and the mark says what the step traded for what, such as `a trade: traded <lost desiderata> for <gained desiderata>`.
A change inside the same likelihood zone shows only as its `+` or `−` mark: it is not a gain or a loss, so no list holds it.
A desideratum that no longer applies after the step is not a loss, so no list holds it.
A 👎 bad line, a ➖ neutral line, a 🎲 chance line and a 🔘 not graded line keep their marks and reasons and have no **Hindsight goals**.

To see whether a better option was open earlier, pick a narrative line in **Show the case as it stood just after**, above the scoreboard.
The scoreboard then shows the case as it stood just after that entry: its states and their maps, its participants and their tabs, its desiderata, its case advice, its next actions, its terms-goal rules, and its path preferences, worked out from the entries up to that line only.
A note above the scoreboard names the entry, and the case narrative still lists every entry.
A point before a missing entry has a standing, even when the whole ledger shows the missing entry instead.
Pick **Now** to see where the case stands at its last entry again.
The tool keeps one pick at a time.
Another case shows where it stands now, and coming back to the first case shows its pick again.
Picking a point in another case, or choosing another source, drops the pick.

---

## Step 5: Read a case from VINCE

VINCE reaches the tool through a connector: an installed package that implements a case reader.
The VINCE connector is installed with the tool.
The **Source** menu always lists **VINCE**, and you can choose it only when these environment variables are set in the shell that starts the tool:

| Variable | Value |
|---|---|
| `VULTRON_VINCE__BASE_URL` | Your own VINCE API base URL. |
| `VULTRON_VINCE__API_TOKEN` | Your own VINCE API credential. |

Without them, the menu marks **VINCE** as not set up, and choosing it says which variables to set.
The page has no field for the credential: the tool reads it only from the environment, never from the page or a configuration file.
The Compose service passes each variable through from your shell by name, so no value is written to any file.
You see only the cases your own credential can see in VINCE.

To read another outside system instead, install its connector package and set `VULTRON_SHADOW__CONNECTOR` to the connector's entry-point name.
The **Source** menu then offers that system in place of VINCE.

Development work, including Coding Agent sessions, uses a test VINCE instance with test credentials, never production VINCE.

The **Not translated** panel lists each fact the connector read and could not translate, with the reason.
The **Not observable** panel lists what the outside system never records; read each one as unknown, not as false.
Its **Reads as unknown** column names the case-state events each fact covers.
Each desideratum that orders one of those events shows as unknown (❔), never as met or broken.
Case advice leaves each such desideratum out when it compares options, so no option gains or loses on it.

---

## Related

- [Configuration reference](../reference/configuration.md) lists the `shadow:` and `vince:` settings.
- [Measuring Your CVD Program](measure_your_cvd_program.md) explains the desiderata the dashboard scores.
