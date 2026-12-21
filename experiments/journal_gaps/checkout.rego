# Independent checkout application for the prior reviews and the small matrix.
# Only the raw observed groups are supplied. Up to four records per desk can
# be in gaps in these two samples. Check that before choosing save numbers.
package gap_checkout

import rego.v1

domain(widths, i) := numbers.range(0, object.get(widths, i, 1) - 1)

# Assign substep numbers. Missing numbers have no effect on the visible states.
# Within one writer, ties are legal but going backwards is not.
reversed(positions, events) if {
	some a in events
	some b in events
	a.agent == b.agent
	a.seq < b.seq
	positions[a.id] > positions[b.id]
}

assignments(groups) := choices if {
	gaps := [e | some g in groups; g.kind == "gap"; some e in g.events]
	count(gaps) <= 4
	widths := {i: count(g.events) |
		some i, e in gaps
		some g in groups
		e in g.events
	}
	choices := {mapping |
		some a in domain(widths, 0)
		some b in domain(widths, 1)
		some c in domain(widths, 2)
		some d in domain(widths, 3)
		slots := {e.id: [a, b, c, d][i] | some i, e in gaps}
		mapping := {e.id: [i, object.get(slots, e.id, 0)] |
			some i, group in groups
			some e in group.events
		}
		not reversed(mapping, gaps)
	}
}

permits(facts) if {
	"approved" in facts
	"tests.pass" in facts
}

permits(facts) if {
	"waiver" in facts
	"signed" in facts
}

stops(facts) if "hold" in facts
stops(facts) if "tests.failed" in facts

decision(facts) := "conflict" if {
	permits(facts)
	stops(facts)
} else := "refuted" if stops(facts)

else := "supported" if permits(facts)

else := "unknown"

state(events, positions, step) := {"evidence": active, "verdict": decision(positive)} if {
	retired := {e.value |
		some e in events
		e.kind == "retract"
		positions[e.id] <= step
	}
	active := {e.id: [e.value, e.evidence] |
		some e in events
		e.kind == "assert"
		trim_prefix(e.value, "!") != "heartbeat"
		positions[e.id] <= step
		not e.id in retired
	}
	claims := {v[0] | some v in active}
	positive := {name |
		some name in claims
		not startswith(name, "!")
		not concat("", ["!", name]) in claims
	}
}

timeline(events, positions) := [state(events, positions, step) |
	some step in sort({[-1, 0]} | {s | some s in positions})
]

changes(path, axis) := [s[axis] |
	some i, s in path
	i > 0
	s[axis] != path[i - 1][axis]
]

histories(groups) := {"verdict": verdict, "evidence": evidence} if {
	events := [e | some g in groups; some e in g.events]
	coordinates := assignments(groups)
	count(coordinates) > 0
	paths := {timeline(events, positions) | some positions in coordinates}
	verdict := {changes(p, "verdict") | some p in paths}
	evidence := {changes(p, "evidence") | some p in paths}
}

relationship(a, b) := "different" if count(a & b) == 0

else := "same" if {
	count(a) == 1
	count(b) == 1
}

else := "uncertain"

axis(a, b) := {"left": count(a), "right": count(b), "shared": count(a & b), "result": relationship(a, b)}

check := results if {
	pool := {pin: histories(g) | some pin, g in input.histories}
	count(pool) == count(input.histories)
	results := [{"verdict": axis(a.verdict, b.verdict), "evidence": axis(a.evidence, b.evidence)} |
		some pair in input.pairs
		a := pool[pair[0]]
		b := pool[pair[1]]
	]
	count(results) == count(input.pairs)
}
