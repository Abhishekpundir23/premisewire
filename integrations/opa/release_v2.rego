package release

import rego.v1

# Treat missing support, negative support and contradictory evidence separately.
status(yes, no) := "conflict" if {
	yes
	no
} else := "supported" if yes

else := "refuted" if no

else := "unknown"

review(row) := {
	"review.required": status("no" in [row.continuous, row.citation], [row.continuous, row.citation] == ["yes", "yes"]),
	"release.approved": status(row.current == "yes", row.continuous == "no"),
	"citation.reusable": status(row.citation == "yes", row.citation == "no"),
	"rerun.required": status(row.current == "no", row.current == "yes"),
}

decisions := [review(row) | some row in input]
