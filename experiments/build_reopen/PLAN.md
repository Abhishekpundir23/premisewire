# Can a reviewer still show a saved two-answer decision?

Compare four ways to reopen the same review. Hold the time at which the
reviewer needs an answer fixed across methods. An earlier grant and a
saved record can both be authentic even when the conclusion is obsolete.

## Fixed inputs

The [fixtures](cases.py) use six synthetic build attempts. The first
three need records from different desks. The last three ask one desk
both questions.

| Attempt | What the reviewer saw |
| --- | --- |
| Two jobs | Each desk saw both jobs finish between polls. |
| Timeout | Each desk saw a timeout and two passing results between polls. |
| Crossing | Desks kept different intermediate polls. The first comparison uses jobs 3 and 2 in that order. |
| Chain | One desk recorded a strict three-job order. A question about jobs 2 and 3 reuses job 2. |
| Tie | One desk recorded a joint save for all three jobs. |
| Separate | One desk missed the order inside each of two disjoint pairs. |

Reuse the [first-answer reference](../build_answer/records.py) to
check each explanation. Enumerate all compatible orders, including
ties. [Rank the remaining pairs](../build_followup/reference.py) by
filtering those orders directly. For each attempt, construct a
previously accepted reply for each of the three complete relations
and one incomplete record. An incomplete record hides one new
position. Use a digest of all the simulated positions and the desk
and context as the journal identifier. Two queries to a single desk
must agree on that identifier and revision.

These 24 openings each have 28 schedules. The SHA-256 of the canonical
JSON list of openings, including expected results and callback order,
is `2b14261d11aafacbe8d69b68e76d1542d3d6b514192d22bc9bd55f0aec908db5`.

## Changes before or during the review

The host checks the first record, then the second, then the first
again. Each phase can end with a change in authority. Sample both
permissions before the first attempt and immediately after each
attempt, even if it failed. Stop on the first problem.

| Schedules per opening | Condition | Expected action |
| ---: | --- | --- |
| 2 | Unchanged or reapproved before opening with the same grants | Show the checked second reply. |
| 4 | Each possible second reply under a new revision | Show the replacement for independent desks. For one journal, the revision changes the first answer too, so return just the new first answer. |
| 2 | Corrected first relation or newly missing first position | Retire the plan and return just the checked first answer. |
| 3 | Either permission withdrawn, or additional poll | Consult neither archive. The new context takes priority over withdrawal. |
| 9 | Outage, target mismatch or substituted row at each of three phases | Withhold a conclusion at the affected read. |
| 6 | Withdrawal or correction at each phase | Withhold a conclusion as soon as authority changes. |
| 2 | Generation change alone, or withdrawal combined with a failed first read | Withhold a conclusion. The approval change takes priority over a failed lookup. |

The new poll duplicates the last observation except in the timeout
case, where it adds the earlier observation of the timeout. A
correction after the first phase or final phase changes the first
record. A correction after the second phase publishes a new second
revision, with a matching first revision for the shared journal.
Faults affect a particular read slot. A fault during the first
phase can disappear before the next phase.

## Comparison

The [scripts](policies.py) have already accepted the historical
packets. Scripts that skip a phase still face any approval change
scheduled during it. All methods use the same current record on
each attempted read, subject to the same target and row checks.

* **Saved files** reuses the earlier second reply in full.
* **Refresh second** keeps the first answer and plan. It checks the
  second permission at opening, before reading the second record and
  at the display boundary. It checks the live target and row against
  that permission and computes the result from the accepted plan.
* **Check both permissions** adds the same approval checks for the first
  record. It trusts the cached first row only if the authority still
  approves the same target and grant. It never reads the first journal.
* **Paired refresh** uses the current product. It must verify the exact
  bookmark and refresh bytes and the sequence of reads against the
  fixture. Each runtime issues and independently verifies every packet.

Score only the claim that a second reply still applies. When one is
supported, distinguish the exact current reply, an obsolete packet and a
missed answer. Count changes of evidence label separately. A display
is unsupported when the method shows a second reply even though the
schedule required withholding it. Count a second read as avoidable when
the opening approvals, first record or immediate approval recheck
would already rule out use of that second record. Count all attempted
journal reads, including failures, and each callback returning approvals
once. Exclude initial acceptance, independent verification and negative
controls from read costs.

Both readers must reject a changed status in every schedule. For each
opening also reject replay after withdrawal and a changed historical
reply before opening any source. Compare the packet stream in fixture
order with one LF per packet for hashing only.

These checks model a trusted host, mutable in-memory authority and
scripted archive responses. A host replaying a stale but internally
consistent bundle can evade every check. Changes after the final sample
are out of scope. The frequencies here describe test coverage.
