"""Byte accounting checks, independent of zlib version-specific compression choices."""

import unittest
from contextlib import redirect_stdout
from io import StringIO

from experiments.transport import measure, table, workloads
from premisewire import canonical, cursor, pack, packet, render


class TransportExperimentTest(unittest.TestCase):
    def test_measured_frames_match_each_replica_prefix(self):
        for trial in workloads():
            with self.subTest(case=trial.name):
                row = measure(trial)
                policy, events = trial.policy, trial.events
                ends = [*range(trial.start + trial.batch, len(events), trial.batch), len(events)]
                self.assertEqual(row["sends"], len(ends))
                forward = reverse = source = binary = 0
                previous = trial.start
                for end in ends:
                    base = cursor(policy, events[:previous])
                    reverse += len(canonical(base).encode()) if previous else 0
                    forward += len(canonical(packet(policy, events[:end], base)).encode())
                    binary += len(pack(policy, events[:end], base))
                    source += len(render(policy, events[:end]).encode())
                    previous = end
                self.assertEqual(row["JSON"], forward)
                self.assertEqual(row["PWB1"], binary)
                self.assertEqual(row["cursor"], reverse)
                self.assertEqual(row["Source"], source)

    def test_table_charges_the_same_return_traffic_to_all_incremental_methods(self):
        trial = next(t for t in workloads() if t.name == "Mixed +1")
        row = measure(trial)
        self.assertGreater(row["cursor"], 0)
        output = StringIO()
        with redirect_stdout(output):
            table([row], round_trip=True)
        headers, _, values = [line.strip("|").split("|") for line in output.getvalue().splitlines()]
        for label, size in zip(headers[4:], values[4:], strict=True):
            key = label.strip()
            overhead = 0 if key.startswith("Source") else row["cursor"]
            self.assertEqual(int(size), row[key] + overhead)
