package release_review

# rows[0] is a complete opening. Other rows are saves or gap endpoints.
# Inputs contain writer IDs, claim values, kinds and the desk name.
retired(rows, index) := {event.value: event.id |
	some group, row in rows
	group <= index
	some event in row.events
	event.kind == "retract"
}

evidence(desk, rows, index) := result if {
	watched := {"approved", concat(".", [desk, "pass"]), concat(".", [desk, "failed"]), concat("", ["!", desk, ".pass"])}
	withdrawn := object.keys(retired(rows, index))
	result := {event.id: event.value |
		some group, row in rows
		group <= index
		some event in row.events
		event.kind == "assert"
		event.value in watched
		not event.id in withdrawn
	}
}

status(desk, support) := "refuted" if {
	concat(".", [desk, "failed"]) in support
} else := "supported" if {
	"approved" in support
	concat(".", [desk, "pass"]) in support
	not concat("", ["!", desk, ".pass"]) in support
}

snapshot(doc, n) := {"ids": object.keys(active), "verdict": status(doc.desk, active)} if {
	active := evidence(doc.desk, doc.rows, n)
}

kind(old, new) := "verdict" if old != new

else := "evidence"

transition(doc, frames, pos) := result if {
	old := frames[pos - 1]
	new := frames[pos]
	old.ids != new.ids
	by := retired(doc.rows, pos)
	removed := [{"id": id, "by": by[id]} | some id in sort(old.ids - new.ids)]
	result := {
		"at": pos, "kind": doc.rows[pos].kind, "before": old.verdict, "after": new.verdict,
		"change": kind(old.verdict, new.verdict), "added": sort(new.ids - old.ids), "withdrawn": removed,
	}
}

first(list) := list[0] if count(list) > 0

else := null

last(list) := list[count(list) - 1] if count(list) > 0

else := null

outcome(opening, closing, moves, gaps, changes) := "changed" if opening != closing

else := "returned" if count(moves) > 0

else := "uncertain" if count(gaps) > 0

else := "evidence" if count(changes) > 0

else := "steady"

report(doc) := result if {
	end := count(doc.rows) - 1
	frames := [snapshot(doc, n) | some n in numbers.range(0, end)]
	count(frames) == count(doc.rows)
	opening := frames[0].verdict
	closing := frames[end].verdict
	positions := numbers.range(1, end)
	gaps := [n | some n in positions; doc.rows[n].kind == "gap"]
	changes := [change | some n in positions; change := transition(doc, frames, n)]
	all_edits := [item.at | some item in changes]
	moves := [item.at | some item in changes; item.change == "verdict"]
	keep := {first(all_edits), first(moves), last(moves)}
	selected := [item | some item in changes; item.at in keep]
	result := {
		"before": opening, "after": closing, "steps": end, "gaps": gaps,
		"outcome": outcome(opening, closing, moves, gaps, changes),
		"first": first(all_edits), "first_verdict": first(moves), "last_verdict": last(moves),
		"changes": selected,
	}
}

reports := [report(doc) | some doc in input]
