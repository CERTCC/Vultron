---
title: "EU Cyber Resilience Act: Duties That Touch CVD (Research Findings)"
status: draft
kind: plan
tracks:
  - "#7225"   # research the CRA's CVD duties from primary sources
  - "#7226"   # publish the CRA crosswalk pages and file each proposal
  - "#7221"   # epic: makers see which CRA duties Vultron's cases and roles meet
  - "#7268"   # epic: the crosswalk's proposals, filed as Ideas
description: >
  What the EU Cyber Resilience Act (Regulation (EU) 2024/2847), its delegated
  regulation on delayed dissemination (Regulation (EU) 2026/881), the
  Commission's guidance and FAQ, and ENISA's Single Reporting Platform material
  require of makers, coordinating CSIRTs and others where coordinated
  vulnerability disclosure is involved. Every claim is cited to its article,
  paragraph or page. It ends with the rulings the crosswalk pages
  (docs/reference/cra_crosswalk/) made and the candidate intersections with
  Vultron behind them, as source material for the follow-up work under #7268 and
  for the profile (#7248). Not a docs page.
related_specs:
  - specs/cs-behavior.yaml (CSB-14)
  - specs/vultron-protocol-spec.yaml (VP-06, VP-11)
relevant_packages:
  - vultron/core/states/cs
  - vultron/enums
  - vultron/measure/profiles
---

# EU Cyber Resilience Act: Duties That Touch CVD

These findings are the source material for the CRA crosswalk pages (#7226). They
are not a docs page. Each claim cites the provision or page that states it. A
claim marked **(guidance)** comes from Commission or ENISA material, which does
not bind; only the two regulations do.

Read on 2026-12-09. Text in quotation marks is copied from the source.

## Sources

| Short name | Source | Status |
|---|---|---|
| CRA | Regulation (EU) 2024/2847, OJ L 20.11.2024, <https://eur-lex.europa.eu/eli/reg/2024/2847/oj> | Binding |
| DR 2026/881 | Commission Delegated Regulation (EU) 2026/881 of 11 December 2025, OJ L 20.4.2026, <https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32026R0881> | Binding |
| NIS2 | Directive (EU) 2022/2555, <https://eur-lex.europa.eu/eli/dir/2022/2555/oj> | Binding (via national law) |
| Guidance | Commission guidance on the application of the CRA, C/2026/6013, OJ C 17.11.2026, <http://data.europa.eu/eli/C/2026/6013/oj> (PDF: <https://ec.europa.eu/newsroom/dae/redirection/document/131455>), linked from <https://digital-strategy.ec.europa.eu/en/library/commission-publishes-new-guidance-support-timely-cyber-resilience-act-implementation> | Not binding |
| Commission FAQ | "FAQs on the Cyber Resilience Act", version 1.4 of 04/09/2026, <https://ec.europa.eu/newsroom/dae/redirection/document/122331> | Not binding; says it is not the Commission's official position |
| Commission page | "CRA reporting obligations", last updated 23 November 2026, <https://digital-strategy.ec.europa.eu/en/policies/cra-reporting> | Not binding |
| ENISA SRP pages | <https://www.enisa.europa.eu/topics/product-security/single-reporting-platform-srp>: FAQ, SRP Glossary v1.7 (27 November 2026), PEC guidance (10 September 2026), list of CSIRTs designated as coordinators (10 September 2026) | Not binding |

EUR-Lex refuses scripted requests, so the regulation texts were read from the
Publications Office copies (`https://publications.europa.eu/resource/celex/<CELEX>`),
which are the same Official Journal texts.

**Correction to the issue:** #7225 calls CELEX 32026R0881 "the implementing act".
It is a *delegated* regulation, adopted under CRA Article 14(9). It sets out only
when a CSIRT may delay passing a notification on. No implementing act under
Article 14(10) (format and procedures of notifications) is named on the
Commission page or in the ENISA material. ENISA's FAQ 19 lists such acts only as
something the Commission "adopts".

## Terms the duties use

- **Manufacturer**: a person who develops or manufactures products with digital
  elements, or has them made, "and markets them under its name or trademark,
  whether for payment, monetisation or free of charge" (CRA Art. 3(13)).
- **Open-source software steward**: a legal person, other than a manufacturer,
  that supports the development of free and open-source software intended for
  commercial activities on a sustained basis (CRA Art. 3(14)).
- **Importer, distributor, authorised representative**: CRA Art. 3(15)–(17).
- **Vulnerability**: "a weakness, susceptibility or flaw of a product with digital
  elements that can be exploited by a cyber threat" (CRA Art. 3(40)).
- **Exploitable vulnerability**: one that "has the potential to be effectively
  used by an adversary under practical operational conditions" (CRA Art. 3(41)).
- **Actively exploited vulnerability**: one "for which there is reliable evidence
  that a malicious actor has exploited it in a system without permission of the
  system owner" (CRA Art. 3(42)). Vulnerabilities found "with no malicious intent
  for purposes of good faith testing, investigation, correction or disclosure"
  should not be subject to mandatory notification (CRA recital 68).
- **Incident having an impact on the security of the product**: CRA Art. 3(44).
  When it counts as *severe*: CRA Art. 14(5).
- **Support period**: the period in which the manufacturer must handle
  vulnerabilities under Annex I Part II (CRA Art. 3(20)). At least five years,
  or the expected use time if shorter (CRA Art. 13(8), third subparagraph).
- **CSIRT designated as coordinator**: the CSIRT each member state designates
  under NIS2 Art. 12(1) (CRA Art. 3(51)).

## When the duties apply

- The CRA applies from 11 December 2027. Article 14 applies from 11 September
  2026 (CRA Art. 71(2)).
- Article 14 applies to every product in scope, including products placed on the
  market before 11 December 2027 (CRA Art. 69(3)). Annex I Part II handling does
  not apply to such older products unless they are substantially modified (CRA
  Art. 69(2); Guidance ¶210).
- Reporting continues after the support period ends; handling does not
  (Guidance ¶210).
- A steward's reporting duties (CRA Art. 24(3)) apply from 11 December 2027
  (Commission page; Commission FAQ 5.5; ENISA FAQ 4). This is the Commission's
  reading of Art. 71(2), which names dates only for the whole Act, for Article 14, and
  for Chapter IV (Articles 35–51, from 11 June 2026).
- No retroactive reporting: a manufacturer that knew of the active exploitation
  before 11 September 2026 does not report it. One that knew of the vulnerability
  but learned of its exploitation later does (Guidance ¶217; Commission FAQ 5.3).

## AC-1: The maker's vulnerability-handling duties

### Article 13: what the manufacturer must do

- **Risk assessment covers handling.** The cybersecurity risk assessment must say
  how the manufacturer applies the Annex I Part II handling requirements (CRA
  Art. 13(3)).
- **Report upstream.** On finding a vulnerability in an integrated component,
  including an open-source one, the manufacturer reports it to the person or
  entity that makes or maintains the component. A fix the manufacturer develops
  is shared with them, "where appropriate in a machine-readable format" (CRA
  Art. 13(6)).
  - Report only on the version the manufacturer integrates, and through the
    maintainer's own CVD process or channel where one exists (Guidance ¶223).
  - No upstream report is needed when the maintainer is known to be aware, when
    the flaw comes only from the integration, or when the component has no
    maintainer (Guidance ¶223–225).
  - The manufacturer need not ensure its fix is accepted (Guidance ¶228).
- **Document vulnerabilities.** The manufacturer documents "vulnerabilities of
  which they become aware and any relevant information provided by third
  parties" and updates the risk assessment (CRA Art. 13(7)).
- **Handle for the support period, with a CVD policy.** Vulnerabilities must be
  handled effectively for the support period (CRA Art. 13(8), first
  subparagraph). The manufacturer must have "appropriate policies and procedures,
  including coordinated vulnerability disclosure policies" to process and
  remediate vulnerabilities "reported from internal or external sources" (CRA
  Art. 13(8), last subparagraph).
- **Keep updates available.** Each security update stays available for at least
  10 years after issue, or for the rest of the support period if longer (CRA
  Art. 13(9)).
- **Latest version only.** For substantially modified versions of software, the
  manufacturer may meet the "remediate without delay" duty for the latest version
  only, if users of older versions get it free of charge (CRA Art. 13(10)).
- **Single point of contact.** The manufacturer designates one "to facilitate
  reporting on vulnerabilities". Users choose their means of communication, and
  it may not be limited to automated tools (CRA Art. 13(17)).
- **User information.** The product comes with the single point of contact,
  where the CVD policy can be found, and the end date of the support period
  (CRA Annex II, points 2 and 7; Art. 13(18)–(19)).
- **Market surveillance.** On reasoned request the manufacturer gives the market
  surveillance authority the information that shows conformity, including of its
  handling processes (CRA Art. 13(22); Art. 53).
- **Penalties.** Breaching Annex I or Article 13 or 14 can bring fines of up to
  EUR 15 000 000 or, for an undertaking, 2.5% of its total worldwide annual turnover
  for the preceding financial year, whichever is higher (CRA Art. 64(2)).

### Annex I Part II: the eight handling requirements

Manufacturers shall (CRA Annex I Part II):

1. Identify and document vulnerabilities and components, including a software
   bill of materials (SBOM) "in a commonly used and machine-readable format"
   covering at least the top-level dependencies. The SBOM need not be public
   (CRA recital 77).
2. Address and remediate vulnerabilities "without delay", including by security
   updates. Where technically feasible, ship security updates separately from
   functionality updates.
3. Apply effective and regular security tests and reviews.
4. "Once a security update has been made available, share and publicly disclose
   information about fixed vulnerabilities": description, affected product,
   impact, severity, and remediation help. "In duly justified cases", when the
   risks of publishing outweigh the benefits, the manufacturer may delay
   publication "until after users have been given the possibility to apply the
   relevant patch".
5. "Put in place and enforce a policy on coordinated vulnerability disclosure."
   The policy should give a structured process through which reports reach the
   manufacturer, directly or through a coordinating CSIRT (anonymously where
   requested), so the manufacturer can diagnose and fix before details reach
   third parties or the public. Machine-readable security policies and bug
   bounties are encouraged (CRA recital 76).
6. Help share information on potential vulnerabilities in the product and in
   third-party components, "including by providing a contact address for the
   reporting of the vulnerabilities".
7. Provide mechanisms to distribute updates securely, automatically where
   applicable for security updates.
8. Disseminate available security updates "without delay" and free of charge
   (unless agreed otherwise for a tailor-made business product), "accompanied by
   advisory messages providing users with the relevant information".

### Others in the supply chain

- **Importers and distributors** that learn of a vulnerability inform the
  manufacturer "without undue delay". If the product presents a significant
  cybersecurity risk, they also inform the market surveillance authorities at
  once (CRA Art. 19(5) and 20(4), second subparagraphs).
- **Stewards** keep a documented cybersecurity policy that fosters effective
  handling of vulnerabilities and voluntary reporting under Article 15, and
  "promote the sharing of information concerning discovered vulnerabilities
  within the open-source community" (CRA Art. 24(1)). Art. 14(1) applies to them
  "to the extent that they are involved in the development" of the product. Art.
  14(3) and (8) apply when a severe incident affects systems they provide for
  development (CRA Art. 24(3)).
- **A substantial modifier** that makes the product available is treated as a
  manufacturer (CRA Art. 22(1)).

## AC-2: Article 14 reporting, and Article 15 voluntary reporting

### What triggers a mandatory notification

- An **actively exploited vulnerability** in the product that the manufacturer
  "becomes aware of" (CRA Art. 14(1)).
- A **severe incident** having an impact on the security of the product (CRA
  Art. 14(3)). It is severe when it can harm the product's ability to protect
  the availability, authenticity, integrity or confidentiality of sensitive or
  important data or functions, or when it can lead to malicious code in the
  product or in a user's systems (CRA Art. 14(5)). An example is an attacker
  putting malicious code into the release channel for security updates (CRA
  recital 68).
- **Not** a vulnerability found for good-faith testing, investigation, correction
  or disclosure, with no evidence of malicious exploitation (CRA recital 68). The
  Commission's examples are a vulnerability disclosed through a bug-bounty programme
  and one found by a test lab working for the manufacturer. Such a vulnerability
  may be reported voluntarily (Commission FAQ 5.2).
- **When "aware" starts the clock (guidance).** The manufacturer assesses a
  suspicious event or a third-party report at once. It is aware when, after that
  initial assessment, it has "a reasonable degree of certainty" that the
  vulnerability is being actively exploited or the severe incident occurred
  (Guidance ¶213–214). The CRA does not require any particular monitoring to
  become aware (Commission FAQ 5.1).
- **Third-party components (guidance).** If an integrated component's
  vulnerability is actively exploited in the product, the product's manufacturer
  reports it. If the flaw cannot be or has not been exploited in the product, the
  manufacturer does not have to report it, but still reports upstream under Art.
  13(6) and may report it voluntarily (Guidance ¶218; Commission FAQ 5.4).
  The component's own manufacturer also reports it, if the component was placed
  on the market (Commission FAQ 5.4).

### Stages, deadlines and contents

| Stage | Actively exploited vulnerability (CRA Art. 14(2)) | Severe incident (CRA Art. 14(4)) |
|---|---|---|
| Early warning | Without undue delay, within **24 hours** of becoming aware. States, where applicable, the member states where the product is known to be available. | Within **24 hours**. States at least whether unlawful or malicious acts are suspected, and the member states where the product is available. |
| Notification | Unless already given, within **72 hours** of becoming aware: general information about the product, the general nature of the exploit and of the vulnerability, corrective or mitigating measures taken and ones users can take, and how sensitive the manufacturer considers the information. | Unless already given, within **72 hours**: nature of the incident, initial assessment, measures taken and ones users can take, sensitivity. |
| Final report | Unless already given, **no later than 14 days after a corrective or mitigating measure is available**: description with severity and impact; where available, information on any malicious actor exploiting it; details of the security update or other corrective measure. | Unless already given, **within one month after the 72-hour notification**: detailed description with severity and impact; the likely threat type or root cause; applied and ongoing mitigation. |
| Intermediate report | On request of the coordinating CSIRT that received it, a report on status updates (CRA Art. 14(6)). | Same (CRA Art. 14(6)). |

Notifications are meant to be updated as the investigation advances (Guidance
¶215).

### Recipient and route

- The manufacturer notifies the coordinating CSIRT and ENISA **simultaneously**,
  through the Single Reporting Platform (SRP) (CRA Art. 14(1), (3)).
- It uses the electronic notification end-point of the coordinating CSIRT of
  the member state of its **main establishment** in the Union: where its
  cybersecurity decisions are predominantly taken, or else the establishment with
  the most employees in the Union (CRA Art. 14(7), first and second
  subparagraphs).
- With no main establishment in the Union, the fallback order is: the member state
  of the authorised representative acting for most of its products, then the
  importer placing most of them, then the distributor making most of them
  available, then the member state with the most users. Under the last rule, the
  manufacturer may keep reporting to the CSIRT it first reported to (CRA Art.
  14(7), third and fourth subparagraphs).
- Picking the wrong CSIRT may get the notification invalidated, and it then must
  be resubmitted (ENISA FAQ 18).

### Duties after the notification

- **Inform users.** The manufacturer informs impacted users, and where
  appropriate all users, of the vulnerability or incident and of mitigations they
  can apply, "where appropriate in a structured, machine-readable format that is
  easily automatically processable". If it fails to do so in time, the notified
  CSIRTs may inform users themselves (CRA Art. 14(8)). This is risk-based: it
  does not require public disclosure, and detail may be limited to the users
  concerned until the vulnerability is mitigated (Guidance ¶220–221).
- **Public awareness of an incident.** The coordinating CSIRT may, after
  consulting the manufacturer, inform the public about a severe incident or
  require the manufacturer to do so (CRA Art. 17(2)).
- **European vulnerability database.** Once a fix or mitigation is available,
  ENISA adds "the publicly known vulnerability" notified under Art. 14(1) or 15(1)
  to the EU vulnerability database (EUVD), "in agreement with the manufacturer" (CRA
  Art. 17(5)).
- **Market surveillance.** The coordinating CSIRTs pass the information that
  market surveillance authorities need on to them (CRA Art. 16(3)).
- **No added liability.** Notifying does not by itself increase the notifier's
  liability (CRA Art. 17(4)).

### When the CSIRT may delay passing a notification on

- **Default.** The coordinating CSIRT that first receives a notification passes
  it on "without delay" through the SRP to the coordinating CSIRTs of every member
  state where the manufacturer says the product is available (CRA Art. 16(2),
  first subparagraph). It need not pass it on if the product is available only in
  its own member state (DR 2026/881 recital 7).
- **Delay on cybersecurity grounds.** "In exceptional circumstances", in
  particular on the manufacturer's request and in light of the sensitivity it
  indicated, the CSIRT may delay for "a period of time that is strictly
  necessary", "including where a vulnerability is subject to a coordinated
  vulnerability disclosure procedure". It must at once tell ENISA its decision,
  its reasons, and when it will pass the notification on (CRA Art. 16(2), second
  subparagraph).
- **The conditions (DR 2026/881).** A delay because of the information's nature
  needs the risks of passing it on to outweigh the benefits and to be beyond what
  handling restrictions such as the Traffic Light Protocol (TLP) or the
  Permissible Actions Protocol (PAP) can mitigate. At least one of these must
  also hold (DR 2026/881 Art. 3):
  - (a) the manufacturer expects an effective mitigation **within 72 hours**. If
    none comes in that time, the CSIRT passes the notification on;
  - (b) the information is enough to create an exploitation technique. The CSIRT
    passes it on once a mitigation is available;
  - (c) the CSIRT can share enough of it for others to mitigate. It passes the
    full notification on once a mitigation is available;
  - (d) the CSIRT learned of the vulnerability as part of a CVD in which it acts
    as trusted intermediary under NIS2 Art. 12(1). It passes the notification on
    "when a delay is no longer strictly necessary and consent for disclosure by
    the parties involved in the CVD is given".
- **CVD case (CRA).** A CSIRT that learned of an actively exploited vulnerability
  through a CVD procedure may delay "until consent for disclosure by the involved
  coordinated vulnerability disclosure parties is given". This does not stop
  manufacturers from notifying it voluntarily (CRA Art. 16(6)).
- **A distrusted CSIRT or platform.** The first CSIRT may delay passing the
  notification to one CSIRT hit by an incident, or whose capabilities it has
  reason to doubt, until the doubt is resolved (DR 2026/881 Art. 4). It may also
  delay using the SRP while ENISA reports the SRP compromised (DR 2026/881 Art. 5).
- **Particularly exceptional circumstances (PEC).** In the 72-hour vulnerability
  notification the manufacturer may state that (a) the vulnerability was exploited
  only in that member state, (b) passing it on would harm that state's essential
  interests, or (c) passing it on poses an imminent high risk. ENISA then gets
  only: that a notification was made, general product information, the general
  nature of the exploit, and that security grounds were raised. If ENISA sees a
  systemic risk, it recommends full dissemination (CRA Art. 16(2), third
  subparagraph). Only these three cases restrict ENISA's access. The DR 2026/881
  conditions do not (DR 2026/881 recital 2).
- **On the SRP (guidance).** PEC is a toggle in the 72-hour notification of a
  vulnerability only, with a delay-reason field and an optional justification.
  The status becomes "72h Submitted under PEC". The CSIRT then decides on
  dissemination and shares by hand (ENISA PEC guidance; SRP Glossary v28–v30).
- **Review.** By 11 September 2028 the Commission reports on the SRP's
  effectiveness and on how delays affected timely dissemination (CRA Art. 70(2)).

### Article 15: voluntary reporting

- Manufacturers "as well as other natural or legal persons" may voluntarily notify
  a coordinating CSIRT or ENISA of any vulnerability, cyber threat that could
  affect a product's risk profile, incident, or near miss (CRA Art. 15(1)–(2)).
- These notifications follow the Article 16 procedure. The CSIRT may prioritise
  mandatory notifications over them (CRA Art. 15(3)).
- When someone other than the manufacturer notifies an actively exploited
  vulnerability or severe incident, the coordinating CSIRT informs the
  manufacturer "without undue delay" (CRA Art. 15(4)).
- The CSIRT and ENISA protect the notifier's information. Voluntary reporting adds
  no obligations the notifier would not otherwise have (CRA Art. 15(5)).
- **On the SRP (guidance):** voluntary reporting "will be introduced in a future
  phase of the platform" (ENISA FAQ 4, 6). As of 2026-12-09 it goes to a CSIRT
  or ENISA by their own channels.

## AC-3: What the delegated act and ENISA's SRP material add

### The delegated regulation

DR 2026/881 is in the section above: the four content grounds (Art. 3), the
CSIRT-specific grounds (Art. 4), and the SRP-compromise ground (Art. 5). It names
TLP and PAP as the handling restrictions to try before delaying (Art. 3; recital
3).

### The Single Reporting Platform (guidance)

- **Status.** Operational since 11 September 2026; upgraded to version 1.5 on
  1 December 2026. ENISA notes its documentation is being updated for that
  version (ENISA SRP page; ENISA FAQ 4).
- **Access.** <https://portal.cra-srp.enisa.europa.eu/>. Assigned Representatives
  (ARs) register with an EU Login account that has multi-factor authentication.
  Each manufacturer has one Primary AR and up to 20 Secondary ARs. The chosen
  CSIRT validates the AR–manufacturer link. The procedure and time vary by CSIRT.
  Up to 20 notifications may be sent while validation is pending (ENISA FAQ 9).
- **No API.** "No Application Programming Interface (API) will be provided at the
  initial release of the SRP, so notifications must be submitted through the
  platform interface. API functionality may be considered in a future phase"
  (ENISA FAQ 15).
- **Fields.** SRP Glossary v1.7 gives each field, its format, and its status at
  each stage (24-hour, 72-hour, final). Among them:
  - Common: notification type, title, summary, member states where the product is
    available, product name and version (a range allowed), product type (default,
    important, critical), end-of-support indicator, component name, "mitigating
    measure expected shortly" (yes, no, already exists), user actions, considered
    sensitivity, measures taken, and measures users can take (fields 1–18).
  - Vulnerability only: CVE ID and EUVD ID (optional at early warning), general
    information (required at 72 hours), date the mitigation became available,
    severity and impact (required in the final report), the time the manufacturer
    became aware (mandatory at early warning), the time exploitation occurred,
    the malicious actor (required in the final report if known), and the PEC
    fields (v19–v30).
  - Incident only: suspected unlawful or malicious acts, nature, mitigation,
    severity, impact, threat type or root cause, awareness time, occurrence time,
    and initial assessment (i31–i39).
  - Free-text AR and CSIRT notes (40–41).
- **Deadline counters.** The SRP counts down the 72-hour and final-report
  deadlines and sends reminders. They do not replace the manufacturer's own duty
  to meet the deadlines (ENISA FAQ 26).
- **Outages.** If the SRP is down, the manufacturer may contact its CSIRT
  directly. It still submits through the SRP once the platform is back (ENISA
  FAQ 25).
- **Help desk.** Coordinating CSIRTs give help-desk support on Article 14
  duties, particularly to small and medium-sized enterprises (CRA Art. 17(6)).

### How member states designate and run the coordinator role

- NIS2 has each member state designate one of its CSIRTs as coordinator for CVD.
  It acts as "a trusted intermediary", at the request of either party, between
  the reporter and the manufacturer or provider. Its tasks: identify and contact
  the entities concerned, assist reporters, and negotiate disclosure timelines and
  manage multi-entity vulnerabilities. It must accept anonymous reports and keep
  reporters anonymous. For impact in several member states, coordinators
  cooperate in the CSIRTs network (NIS2 Art. 12(1)).
- ENISA lists a coordinating CSIRT contact for all 27 member states, last
  updated 10 September 2026 (ENISA list of CSIRTs designated as coordinators).
- **Where states differ:**
  - Each CSIRT runs its own AR validation procedure and timing (ENISA FAQ 9).
  - Member states may integrate the CRA end-point into a national single entry
    point for several reporting regimes (CRA recital 72).
  - Penalty rules are set nationally (CRA Art. 64(1)).
  - Safe-harbour protection for researchers is left to each member state. The
    CRA only encourages guidelines on not prosecuting researchers (CRA recital
    75).
- **Not yet published, or not found:**
  - No implementing act under CRA Art. 14(10) on notification format and
    procedures was found (see the correction above).
  - The SRP does not take voluntary notifications yet (ENISA FAQ 4).
  - The Commission's page announcing the guidance refers to a "Digital Omnibus
    published in November 2025"; the guidance itself does not mention it (its
    footnote 2 cites only the 2026 work programme, CELEX 52025DC0870). The Digital
    Omnibus, COM(2025) 837 (2025/0360(COD)), read from the Publications Office copy
    (cellar ebf17714-c56e-11f0-8da2-01aa75ed71a1), does not amend the CRA: it "leaves
    unchanged the underlying legal requirements for incident reporting". Its Article 6
    amends NIS2 only in Art. 23, a new Art. 23a and Art. 30(1). Art. 23a(1) has ENISA
    build a single entry point for incident reporting and, "without prejudice to
    Article 16 of Regulation (EU) 2024/2847", lets it build on the SRP. A new Art. 23(12)
    counts a CRA Art. 14(3) severe-incident notification as NIS2 reporting. NIS2 Art. 12
    (CSIRTs designated as coordinators) is not amended. The EESC opinion INT/1108
    (adopted 18 March 2026,
    <https://dm-publicapi.eesc.europa.eu/v1/documents/EESC-2025-03929-00-00-AC-TRA-EN.docx/pdf>)
    reviews it. Not checked: where the proposal stands in the legislative procedure.
  - No source read here describes a CSIRT's internal procedure for deciding on a
    delay beyond DR 2026/881.

## Shape of the crosswalk deliverable

The crosswalk pages are in `docs/reference/cra_crosswalk/`. A change to a CRA claim
changes the page that makes it, in plain language with no formal notation, and the
claim keeps its citation to the provision.

- **A CRA profile over Vultron's desiderata and measures**: built as the EU CRA
  Profile, the `CRA` benchmark profile in `vultron/measure/profiles/cra.py`
  (ADR-0239, CEH-11). The profile page includes its generated table,
  `docs/reference/cra_crosswalk/_profile_cra.md` (`uv run profile-docs --write`),
  rather than restating it. An entry gives one of five verdicts (met, missed, open,
  does not apply, unknown), or none when it needs an event no case holds or its text
  sets no time limit. Each entry cites its texts with their legal force (binding
  provision, recital, Commission guidance) and lists what it assumes. Confirm or drop
  entries by changing the profile, not the page. The symbols in I-21 to I-56 are
  shorthand for this note only.

## Rulings the follow-up work rests on

The crosswalk pages (`docs/reference/cra_crosswalk/`) settle these items. The proposals
they file are Ideas under Epic #7268.

- **I-42: a reporting duty in law leaves the embargo unchanged.** A CRA report to a
  CSIRT or ENISA is not a breach and does not end the embargo; an authority that joins
  the case is bound by embargo consent like any participant. Reason (maintainer,
  2026-12-09): the report "needs to be handled per the requirements in the
  regulations", so the regulation, not Vultron's embargo, governs it (recorded with
  the maintainer's full words at
  <https://github.com/CERTCC/Vultron/issues/7226#issuecomment-7565891379>). Vultron supports
  it by inviting the authority as `OBSERVER` (#7269) or by a call-out that sends a
  notice built from a CSAF projection (#7270).
- **I-26: a mitigation is not a new proposal.** ADR-0228 makes mitigation available a
  case fact, which the event history records (CEH-04-029, #6908); a CRA entry that
  counts "corrective or mitigating" measures reads the earlier of F and that fact.
- **Annex I Part II(4) is each vendor's publication, not F before P.** For each vendor
  with F, its "fix published" (CEH-04-031) is in the history by close, in any order
  with P; a missing one at close is a miss. Maintainer, 2026-12-10: "I think the fix
  published mapping is correct". The fact is case-level and names no vendor, so a
  case with several vendors cannot be judged per vendor until it does (#7300).
- **I-25: the final report's 14 days start at the later of F (or mitigation available)
  and the vendor's awareness of A.** No source addresses F ≺ A by more than 14 days.
  Reason (maintainer, 2026-12-10): "if you didn't know attacks were happening until >14
  days after fix ready/fix public, then you couldn't possibly ever meet the
  requirement".
- **I-22: an upper limit on F to publication belongs to a CVD program's own profile.**
  The desiderata keep rewarding any positive margin. The CRA gives no number, and the
  EU CRA Profile invents none (ADR-0239) and holds no F-to-publication interval
  entry; its Annex I Part II(4) entry checks only that fix published is in the case
  by its close (CEH-11-011). A program states its limit in a profile of its own.
- **An entry's legal force uses CRA terms: binding provision, recital, or Commission
  guidance.** A binding provision is an article or annex of the CRA or of DR 2026/881;
  a recital explains and binds no one; guidance is the Commission's reading. Reason
  (maintainer, 2026-12-10): "it'd be better to use terms that folks who understand the
  CRA would understand and be familiar with". It replaces the earlier "duty" and
  "expectation", which no CRA text uses; prose says "obligation", the CRA's word.
- **"Fix before public" rests on recital 76.** Annex I Part II(4) orders a publication
  after the fix, not the fix before public awareness, and P is one case-wide event that
  any party can cause, so the entry cites the recital and says the link is the
  crosswalk's reading. Maintainer, 2026-12-10, kept the entry on recital 76 ("1.");
  the EU CRA Profile cites the recital too.
- **I-55: CRA duties sit beside case advice, as a profile.** An action rule names a
  possibility; the profile (#7248) holds obligations.
- **Stewards: Vendor or Coordinator.** I-1 maps a steward to `VENDOR`; the pages
  keep that for a steward that develops the product and give `COORDINATOR` to one that
  supports a project without developing it, because that role coordinates without
  making a fix.
- **Roles: no new role.** A CRA manufacturer is `VENDOR` and a coordinating CSIRT is
  `COORDINATOR`; a party's CRA status is a fact on its participant record (#7272),
  because a role is a position in one case.

## AC-4: Candidate intersections with Vultron

Each item is one claim for the crosswalk Task (#7226) to confirm or drop, cited by
its label (I-1 to I-56).

### Roles

- **I-1.** A CRA **manufacturer** maps to Vultron's `VENDOR` role (`CVDRole`,
  `vultron/enums/roles.py`), and so does a **steward** for the duties Art. 24 gives it.
- **I-2.** A **CSIRT designated as coordinator** acting as trusted intermediary (NIS2
  Art. 12(1)) maps to Vultron's `COORDINATOR` role. Its NIS2 tasks (find and contact the
  entities, negotiate timelines) are what a Vultron coordinator does in a case.
- **I-3.** A **finder or researcher**, and an **importer or distributor** passing a
  vulnerability on (CRA Art. 19(5), 20(4)), map to `REPORTER`.
- **I-4.** **Users** that apply updates (CRA Art. 14(8); Annex I Part II(8)) map to
  `DEPLOYER`.
- **I-5.** **ENISA, the receiving CSIRTs in other member states, and market surveillance
  authorities** have no Vultron role. They receive reports outside the case, unless one
  joins as `OBSERVER`.

### Case states and deadlines

- **I-6.** CRA "actively exploited" (Art. 3(42)) corresponds to the case's **Attacks
  Observed (A)** state. The move to A is the event that can start a vendor's 24-hour
  clock.
- **I-7.** The 24-hour and 72-hour clocks run from when the manufacturer **becomes aware
  of exploitation** (Guidance ¶213), not from report receipt. Vultron's Report
  Management (RM) received state and the vendor-aware state (V) are therefore not the
  trigger, but the time A is recorded can be the evidence.
- **I-8.** The final report's 14-day clock runs from when a fix or a mitigation **is
  available**. The nearest case state is **Fix Ready (F)**, but F records a fix, so a
  mitigation that is not a fix has no case state.
- **I-9.** A Vultron case could hold the data an SRP notification needs: product and
  version, CVE ID, the time A was recorded, the time F was reached, and mitigations. The
  SRP has no API (ENISA FAQ 15), so Vultron could prepare a notification but not submit
  it.
- **I-10.** No requirement in `specs/` and no code in `vultron/` tracks a deadline for a
  report to an authority (searched 2026-12-09), so a vendor tracks the 24-hour, 72-hour
  and 14-day deadlines outside the case.

### Embargo and disclosure

- **I-11.** Annex I Part II(4) (disclose a fixed vulnerability once an update exists,
  optionally delayed until users can patch) agrees with an embargo that ends when the
  fix is ready or deployed.
- **I-12.** **Possible conflict to test.** In Vultron a participant that observes
  attacks during an embargo starts its termination (VP-11-007) by reporting them to the
  CASE_MANAGER (CSB-14-006), which then SHOULD end the embargo for the Case Owner
  (CSB-14-001); after A no new embargo may be sought (VP-06-001, CSB-14-003). The CRA
  lets the coordinating CSIRT hold an actively exploited vulnerability notification back
  "until consent for disclosure by the involved coordinated vulnerability disclosure
  parties is given" (CRA Art. 16(6); DR 2026/881 Art. 3(d)), so it assumes CVD consent
  can still be pending after exploitation. The CRA delay concerns passing the
  notification to other CSIRTs, not public disclosure, so the two may not conflict. The
  crosswalk must decide which.
- **I-13.** The CRA's information-sensitivity field and the TLP/PAP handling rules (DR
  2026/881 Art. 3) correspond to Vultron's embargo as a sharing restriction, but TLP
  marking has no Vultron counterpart.
- **I-14.** Art. 14(8) user notification "in a structured, machine-readable format" and
  Annex I Part II(8) advisories map to Vultron's CSAF projection.

### Reports to authorities and others

- **I-15.** The CSIRT informing the manufacturer of a third-party report (CRA Art.
  15(4)) corresponds to a Vultron coordinator offering a report to the vendor.
- **I-16.** Upstream reporting (CRA Art. 13(6)) and the third-party component rules
  (Guidance ¶218, ¶223) correspond to adding the component's maintainer to the case as a
  second `VENDOR`, so the case becomes multi-party.
- **I-17.** Passing a notification to the CSIRTs of each member state where the product
  is available (CRA Art. 16(2)) happens through the SRP, outside the case. If a CSIRT
  joins the case, it does so as a `COORDINATOR` or `OBSERVER`.
- **I-18.** EUVD publication "in agreement with the manufacturer" (CRA Art. 17(5)) is a
  disclosure step that a case's vendor would approve, like a CVE record.
- **I-19.** A published CVD policy and single point of contact (CRA Annex I Part II(5),
  (6); Annex II point 2) correspond to a vendor's published disclosure policy, including
  a Vultron default embargo.
- **I-20.** The vulnerability records the manufacturer must keep (CRA Art. 13(7)) could
  draw on the case ledger as evidence of how a vulnerability was handled.

### Desiderata, measures and metrics

Vultron's measures judge a case by what happened in it, and the CRA's duties are mostly
orderings and deadlines over the same events. The catalog has 26 ordering desiderata in
five themes: Defense, Awareness, Warning, Embargo and Handling
(`docs/topics/measuring_cvd/_desiderata_catalog.md`, generated from
`vultron/measure/baselines/desiderata.py`). The other kinds of measure are path
preferences (counts, ratios or marks over a history), conformance orderings that the
protocol enforces, and timing measures: intervals, signed margins, dwell times, spreads
and counts. A Service Level Expectation (SLE) is a limit on an interval
(`docs/topics/measuring_cvd/what_makes_a_case_go_well.md` § "Kinds of measure";
`docs/topics/measuring_cvd/margins_and_intervals.md`). The events are Vendor Awareness
(V), Fix Ready (F), Fix Deployed (D), Public Awareness (P), Exploit Public (X), Attacks
Observed (A), report receipt, validation, acceptance and closure (R, Va, Ac, C), joining
(J), embargo agreement (S), embargo start (E) and embargo exit (Ex). ExOwn is an exit on
the embargo's own terms. The items are grouped by theme.

#### Defense: a fix is ready, or deployed, before the exposure

- **I-21.** The CRA has each vendor publish a fixed vulnerability once its own security
  update exists (Annex I Part II(4)). When that publication is what makes the
  vulnerability public, the case meets F_i ≺ P for that vendor. P is one case-wide
  event, so a P caused earlier by someone else fails F_i ≺ P without any CRA breach by
  the vendor. The allowed delay "until after users have been given the possibility to
  apply the relevant patch" aims at D ≺ P.
- **I-22.** The same point makes publication a duty once the update exists, which bounds
  the margin m(F ≺ P) from above. The desiderata reward any positive margin, so a very
  late P after F counts as a success that the CRA may treat as non-compliance.
- **I-23.** "Address and remediate vulnerabilities without delay" (Annex I Part II(2))
  is a duty on time to fix (V_i to F_i), the starting-set measure that SLEs most often
  limit. The CRA sets no number, so the SLE is the CVD program's choice.
- **I-24.** Secure and, where applicable, automatic update distribution and
  dissemination "without delay" (Annex I Part II(7), (8)) are duties on time to deploy
  (F to D_k). They serve D ≺ X and D ≺ A, and automatic updates are the only route to D
  ≺ P (`docs/topics/background/cvd_success.md`, "Fix Deployed Before Public Awareness").
- **I-25.** By the time a vendor must report, A has happened, so F ≺ A and D ≺ A are
  already decided. The final report is due 14 days after a fix or mitigation is
  available (CRA Art. 14(2)(c)), an SLE on the interval from F to the final report. When
  F ≺ A by more than 14 days, a literal reading puts that deadline before the vendor
  became aware. No source read here addresses that case, so it is an open reading.
  A public exploit (X) starts no CRA duty: reporting turns on "reliable evidence that a
  malicious actor has exploited it" (CRA Art. 3(42)), so F ≺ X has no CRA deadline.
- **I-26.** The CRA counts "corrective or mitigating" measures (Art. 14(2)(b), (c)),
  and DR 2026/881 Art. 3(a) "an effective risk mitigation measure, such as a security
  update or user guidance". Every Defense desideratum and timing measure reads F, a
  fix. A case with only a mitigation fails F ≺ A even where the CRA treats a measure
  as available (see I-8).
- **I-27.** For software with later substantially modified versions, the vendor may
  meet the remediation duty for the latest version only, if users of earlier versions
  get it free of charge (CRA Art. 13(10)). F_i is one event per vendor, not per
  version, so a fix for the latest version only looks like a complete F_i.
- **I-28.** The fix spread and the last-fix gap measure the slowest vendor. CRA Art.
  13(6) has an integrator share its own fix upstream, so an integrator's F can come
  before the component maintainer's. The case does not record which vendor's fix a
  deployer deployed (`docs/topics/measuring_cvd/defense_before_exposure.md` § Timing),
  so it cannot tell an upstream fix from the integrator's.

#### Awareness: a vendor knows, validates or accepts before the exposure

- **I-29.** Mandatory reporting starts at A (CRA Art. 14(1); recital 68), the event at
  which V ≺ A and Ac_i ≺ A are decided. When V ≺ A fails, the vendor learns of the
  vulnerability from its exploitation, for example from a CSIRT under CRA Art. 15(4),
  and its 24-hour clock starts at about V.
- **I-30.** The CVD policy and contact address (Annex I Part II(5), (6); Art. 13(8)) are
  what make V ≺ P, V ≺ X and Va_i ≺ P achievable, and with prompt acceptance Ac_i ≺ P
  and Ac_i ≺ X. The intake measures (time to validate, time to accept, report to case)
  are the timing of that policy. The CRA sets no intake deadline.
- **I-31.** The Commission asks for an immediate initial assessment of a suspected
  actively exploited vulnerability, with awareness set at "a reasonable degree of
  certainty" (Guidance ¶213–214). That is a vendor's judgement that A applies to its
  product. The case has one case-wide A, and another participant can report it before
  the vendor reaches that judgement, so the vendor's moment of certainty has no event.
- **I-32.** The path preference "a report is judged correctly" corresponds to the
  vendor's duty to confirm that a reported vulnerability is real and applies to its
  product (Guidance ¶235), and to recital 68's line between good-faith findings and
  exploitation.
- **I-33.** A vulnerability is "known" for the rule against placing products on the
  market with known exploitable vulnerabilities once it is in a public database such as
  the EUVD (Guidance ¶233), and it "may also be known" once it reaches the manufacturer
  through coordinated disclosure (Guidance ¶234). V_i is then the earliest time it can
  be known through the case.
- **I-34.** Upstream reporting (CRA Art. 13(6)), and a CSIRT informing the manufacturer
  of a third-party report (CRA Art. 15(4)), move V along the supply chain. Notification
  spread (first V to last V) measures how fast that happens, and V_i ≺ F_j (Handling,
  contested) is the desideratum it serves.
- **I-35.** Importers and distributors inform the manufacturer "without undue delay"
  (CRA Art. 19(5), 20(4)). That is an interval from their awareness to the vendor's V,
  and their awareness is a case event (R_i) only if they join the case.

#### Warning: the public is warned before the harm

- **I-36.** Informing impacted users after A, possibly only those users (CRA Art. 14(8);
  Guidance ¶220), is a warning short of P. P is one case-wide event
  (`docs/topics/measuring_cvd/what_a_case_records.md` § "Public awareness is one
  event"), so P ≺ A, P ≺ X and the public-exposure dwell time cannot see a targeted
  warning.
- **I-37.** A CSIRT may inform users when the vendor does not (CRA Art. 14(8)) and may
  inform the public about a severe incident (CRA Art. 17(2)). Both are P caused by a
  coordinator, which the model already allows (`docs/topics/background/cvd_success.md` §
  "Acting on the preferences in a case").
- **I-38.** The exposure dwell times (public, exploit and unfixed exposure) measure what
  the Commission asks a vendor to weigh when it limits disclosure detail against
  residual risk (Guidance ¶220–221). The CRA sets no limit on any of them. X ≺ A has
  no CRA counterpart either: a public exploit with no attacks starts no duty (I-25).
- **I-39.** EUVD publication once "a security update or another form of corrective or
  mitigating measure is available" (CRA Art. 17(5)) is a disclosure after F or a
  mitigation. If no P came earlier, it is a P, but the case records only the first P, so
  an EUVD entry after an earlier P is not an event.

#### Embargo: an embargo starts, or ends on its own terms, before the exposure

- **I-40.** The Annex I Part II(4) delay "until after users have been given the
  possibility to apply the relevant patch" bounds an embargo after the fix. Vultron's
  path preference "an embargo is as short as the fixes allow", the desideratum F_i ≺
  ExOwn, and the 30-day extension threshold after every fix is ready (a choice of this
  prototype) measure the same thing. The crosswalk should compare the CRA bound with
  that threshold.
- **I-41.** The path preference "the embargo does not outlive public awareness, a public
  exploit or observed attacks" uses a 24-hour default allowance after A. The CRA lets a
  coordinating CSIRT delay dissemination until the CVD parties consent (CRA Art. 16(6);
  DR 2026/881 Art. 3(d)), or for 72 hours while a mitigation is expected (DR 2026/881
  Art. 3(a)). These are different audiences (other CSIRTs, not the public), but the
  crosswalk should check whether a CRA-driven delay would be marked as outliving A (see
  I-12).
- **I-42.** A mandatory notification goes to the CSIRT and ENISA within 24 hours of
  awareness (CRA Art. 14(1), (2)), and neither is a signatory to the case's embargo.
  VP-08-006 and EMB-11-001 say a participant SHOULD NOT share the report with a newly
  invited participant until it accepts the embargo. Neither names a party outside the
  case, such as a CSIRT, and the case cannot observe sharing by other routes
  (`docs/topics/measuring_cvd/what_makes_a_case_go_well.md` § "Conformance orderings").
  The crosswalk should decide whether a CRA notification during an embargo is a breach,
  an allowed exception, or impossible because A ends the embargo first. A voluntary
  report under Art. 15 can happen during an embargo with no A at all.
- **I-43.** DR 2026/881 Art. 3 names TLP and PAP handling restrictions as the
  alternative to delaying dissemination. Vultron restricts sharing only by embargo
  signatory (the conformance ordering S_k before case content, CM-10-004, CM-10-005), so
  it has no counterpart to sharing under a handling marking.
- **I-44.** The CRA sets no rule on embargo length, revisions, RSVP deadlines or
  proposals. Its only time limits near an embargo are "strictly necessary" (CRA Art.
  16(2)) and the 72-hour mitigation window. The embargo path preferences (Invites
  answered before the RSVP deadline, few revisions, terms marks) and timing measures
  (decision latency, time in Revise, pocket-veto rate, lapse count) therefore have no
  CRA counterpart.
- **I-45.** The CRA does not require or forbid an embargo. Recital 76, though, expects
  the CVD policy to let the manufacturer "diagnose and remedy" a vulnerability "before
  detailed vulnerability information is disclosed to third parties or to the public".
  That is what an embargo does, so E ≺ P and F_i ≺ ExOwn match an expectation in a
  recital, not a duty in an article. ExOwn ≺ P, an embargo that ends on its own terms
  before the public learns, fits the same recital. E ≺ X, E ≺ A, ExOwn ≺ X and
  ExOwn ≺ A have no CRA counterpart.

#### Handling: reports are accepted, and vendors learn, before fixes

- **I-46.** Ac_i ≺ F_i, with the conformance ordering that F_i comes only after the
  vendor's report is Accepted, Deferred or Closed (CSB-18-001), corresponds to the
  policies and procedures to "process and remediate" reported vulnerabilities (CRA Art.
  13(8)).
- **I-47.** After the support period, handling duties end but reporting continues
  (Guidance ¶210; CRA Art. 69(3) for products placed on the market before 11 December
  2027). A vendor past end of support has no duty to reach F, so the crosswalk should
  decide whether desiderata that need its F still count against it. The SRP's
  end-of-support field (Glossary field 11) records that fact, and no case fact does.
- **I-48.** CRA duties outlive the case: updates stay available for at least 10 years
  or the rest of the support period, whichever is longer (CRA Art. 13(9)), and
  reporting continues after closure. Case duration
  and time open after disclosure measure nothing the CRA bounds.
- **I-49.** The process-health measures (gap rate, regression and refusal counts, clock
  skew) have no CRA counterpart, but clock skew tells a reader whether a vendor's
  claimed time on its A report can serve as evidence of when it became aware (see
  I-51).

#### Timing across themes

- **I-50.** The Article 14 deadlines are SLEs that start at the vendor's awareness of A:
  24 hours to the early warning and 72 hours to the notification (CRA Art. 14(2)(a),
  (b)). A report to an authority is not ledgered, so neither interval has an end event.
  The measure needs a new case event or a record kept outside the case.
- **I-51.** The CRA clock starts at the vendor's awareness, which is the claimed time on
  the vendor's own A report, not the CASE_MANAGER's commit stamp
  (`docs/topics/measuring_cvd/margins_and_intervals.md` § "Which clock to use"). The SRP
  also asks when exploitation occurred (Glossary v26a), a time before awareness that the
  case does not record.
- **I-52.** For a severe incident, the final report is due one month after the 72-hour
  notification (CRA Art. 14(4)(c)). Neither end is a case event, and a severe incident
  in the vendor's own systems is not a case event at all.
- **I-53.** DR 2026/881 Art. 3(a) lets the CSIRT delay while the manufacturer expects a
  mitigation "within 72 hours". Read as an SLE, it runs from the manufacturer informing
  the CSIRT to the mitigation; the text does not name the start. Missing it ends the
  delay. The Commission's review of how
  delays affected timely dissemination (CRA Art. 70(2)) measures the CSIRT layer,
  outside any case.

#### Judging against chance, and case advice

- **I-54.** Vultron judges a desideratum against the chance of meeting it
  (`docs/topics/measuring_cvd/judging_against_chance.md`). The CRA judges a vendor by
  deadlines and duties met, not against chance, so a CRA-compliant vendor can still
  score low on skill, and the reverse. The crosswalk should present the two as separate
  questions.
- **I-55.** An action rule "names a possibility, not a duty" (`CONTEXT.md` § "Case
  Advice"). The CRA's duties, such as "on A, notify within 24 hours", fit the
  action-rule pattern (a vendor position, a role, an action), but as duties. The
  crosswalk should decide whether they belong in case advice as authored rules, or
  beside it as a separate set of obligations.
- **I-56.** ENISA's trend report every 24 months from the notifications (CRA Art. 17(3))
  may give base rates for A in products on the EU market. Vultron's chance models do not
  use observed base rates, so this is a possible data source, not a match.
