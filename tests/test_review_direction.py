"""Only one selected historical destination crosses this boundary."""

import unittest
from itertools import permutations

from premisewire import WireError
from premisewire.review_direction import review_destination


def changed(**fields):
    return dict(id="note", attention="new", cause=dict(kind="change", revision=3, fields=fields))


class ReviewDestination(unittest.TestCase):
    def test_all_status_combinations_and_simultaneous_receipt(self):
        for old, new in permutations(("supported", "refuted", "unknown"), 2):
            row = changed(status=[old, new], receipt_current=[True, False])
            expected = dict(id="note", field="status", revision=3, after=new, now="unverified")
            result = review_destination(row, "status")
            self.assertEqual(result, expected)
            result["after"] = "untrusted"
            self.assertEqual(review_destination(row, "status"), expected)
            self.assertIs(review_destination(row, "receipt_current")["after"], False)

    def test_reject_missing_field_or_malformed_neighbor(self):
        for row in [
            changed(receipt_current=[True, False]),
            changed(status=["supported", "unknown"], receipt_current=[False, 1]),
            changed(status=["supported", "supported"]),
            changed(status=["refuted", "unknown"], extra=[1, 2]),
            changed(status=["supported", "unknown"]) | dict(ticket="private"),
        ]:
            with self.assertRaises(WireError):
                review_destination(row, "status")
        for field in [None, True, ["status"], "both", "receipt", "Status"]:
            with self.assertRaises(WireError):
                review_destination(changed(status=["supported", "unknown"]), field)

    def test_non_change_is_never_a_destination(self):
        for cause in [
            None,
            dict(kind="withheld"),
            dict(kind="access"),
            dict(kind="lost", revision=3),
        ]:
            row = dict(id="note", attention="new" if cause else "clear", cause=cause)
            with self.assertRaises(WireError):
                review_destination(row, "status")
