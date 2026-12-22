# Does the saved answer still apply?

Suppose one service checked a local publication record and another worker
reopens the answer later. Can the worker still show it as current? What
does each extra read buy? Score at a fixed display boundary after a
scheduled change, regardless of the method's running time.

## Inputs fixed before the comparison

Use the [six synthetic histories](cases.py) in order. They cover reversed
job numbering, a joint save, two gaps, a timed-out and skipped check,
overlapping observation intervals and a 16-job control. The SHA-256 of
their canonical JSON array is
`4f80c22ed26806948d528b557a398c371a11c931b3b62108b26b3160c60272c3`.

For each open question, use [the prior archive reference](../build_answer/records.py)
to construct before, together, after and both positions missing. It checks
the outcomes by filtering actual possible schedules, with a counting
recurrence for the wide control. Each of these four rows becomes the
verified historical answer at revision 1 in turn. Save the bookmark once
and exclude that shared initial verification from refresh costs.

Each of the 24 openings faces the following 15 schedules, independently.

| At the display boundary | Schedules per opening | Required treatment |
| --- | ---: | --- |
| Same permission, journal and answer | 1 | Retain the answer |
| Revision 2 with each of the four records | 4 | Show the new answer, even if the relation or evidence label stayed the same |
| Permission withdrawn or one more unchanged poll before opening | 2 | Withhold the answer without consulting the archive |
| Read fails, journal target differs or returned row differs from the approved row | 3 | Withhold the answer |
| During the read the host withdraws permission, adds a poll, approves a correction or changes only the generation | 4 | Withhold the answer |
| The read fails and permission changes during the same interval | 1 | Report the authority change, withhold the answer |

A checked missing position has a valid packet with an uncertain
conclusion. A failed read supplies no current packet. Count these
separately. A generation change with otherwise identical data simulates
withdrawal and reapproval between observations. It requires a retry.

## Compared policies

* **Cache alone** presents the earlier packet without checking anything.
* **Cache with authority** checks permission and the active context at
  both boundaries. It only reuses a projection for the identical target
  and grant. It cannot observe a missing or replaced journal.
* **Live script, one check** reads authority once, checks the active
  context and permission, and requests the selected row if permitted.
  It verifies the row against the grant and computes a local answer.
* **Live script, two checks** does the same and withholds the result on
  any change to the ending authority.
* **Checked refresh** uses the product with the same trusted inputs.
  Require a second independent implementation in Node.js to reproduce
  all Python packets and callback counts.

The direct scripts receive valid host inputs and the previously checked
conditional outcomes. They need no incoming packet parser. Use one
deterministic host callback model for all methods. Give every method the
same opening state, archive response and scheduled closing state. The
trusted service checks the requested target against its live target. We
model this check with opaque fixture identifiers derived from the source
records. This study measures logical callbacks, without database timing,
transport, polling delays or concurrent threads.

## Score and controls

Fix the required status and current answer for each schedule independently
of the refresh implementations. A supported display requires stable
authority, the original context, permission, a reachable matching archive
and the exact authorized answer. The study records the following metrics.

* Correct current packets and missed ones out of all supported displays.
* Unsupported claims when a display needed to be withheld.
* Obsolete packets when a current replacement existed, separating those
  whose evidence label also differed.
* Authority reads, live archive attempts including failures, and total
  canonical bytes of the refresh messages only.

An unsupported claim is a failure of this display requirement. Its label
might happen to agree with a later successful check. Give every schedule
equal weight. These frequencies do not estimate customer incident rates.

Verify the original bookmark, both authority digests, status and exact
current packet. Check one issue and one independent verification per
schedule and runtime. Count reads for one issue, excluding separate
verification and tamper trials. Reject an altered status on each packet.
For each opening also refuse a previously current packet after withdrawal
and a changed historical packet before reading authority. Preserve every
original input. Hash the refresh packets in fixture order with one LF
appended to each packet only for hashing.
