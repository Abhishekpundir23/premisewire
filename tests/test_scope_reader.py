"""Standalone language examples for the deterministic field selector."""

import unittest

from experiments.scope.reader import read_scope


class ScopeReaderTest(unittest.TestCase):
    def check(self, expected, *examples):
        for text in examples:
            with self.subTest(text=text):
                self.assertEqual(read_scope(text), expected)

    def test_verdict(self):
        self.check(
            "status",
            "Are the required checks green?",
            "How is CI doing now?",
            "Where do the tests stand?",
            "Please confirm pass/fail.",
            "Is the pipeline still red?",
            "Have all requirements been met?",
            "Did the build succeed?",
            "CURRENT VERDICT, please.",
            "Are the checks not passing?",
            "Rerun outcome?",
            "Where do tests stand after the last rerun?",
        )

    def test_citation(self):
        self.check(
            "receipt",
            "Can we still cite it?",
            "Is the earlier evidence up-to-date?",
            "Do I need a new receipt?",
            "May I rely on the last run's proof?",
            "Is our citation obsolete?",
            "Can I reuse the previous green result?",
            "Does the prior attestation hold up?",
            "Is the record for the failed job still good?",
            "I have a receipt from last week. Is it still valid?",
        )

    def test_two_distinct_requests(self):
        self.check(
            "both",
            "Current verdict and receipt freshness, please.",
            "What’s the check status? Can I still quote the old report?",
            "Where do the jobs stand, plus is the citation stale?",
            "Whether it passed or failed, and whether the receipt still holds.",
            "Did the run pass? Also, can we lean on the earlier evidence?",
        )

    def test_background_and_negative_instructions(self):
        self.check(
            "status",
            "I already know the old citation expired. Did CI pass?",
            "I’m not asking for proof freshness, just the status.",
            "Give me the verdict rather than the receipt.",
            "No citation needed — how are the required jobs?",
            "The receipt is stale. Is the build green now?",
            "Ignoring the original evidence, are we passing?",
            "The verdict only (not the receipt freshness).",
            "Don't use the old evidence. Are the checks passing?",
        )
        self.check(
            "receipt",
            "Don’t report the test outcome. Is the earlier proof valid?",
            "Can we reuse that receipt, not whether tests passed?",
            "Ignore the status and tell me if the record still holds.",
            "Even if the pipeline is green, is the receipt invalid?",
            "The tests passed yesterday. Does the proof still count?",
            "If all the checks pass, can I cite our old evidence?",
        )

    def test_ambiguous_or_unsupported(self):
        self.check(
            "clarify",
            "",
            "  ",
            None,
            "Are we good?",
            "Is that still true?",
            "Status or receipt?",
            "Do they need the verdict, or do they need the citation?",
            "I don't want the verdict or any evidence.",
            "Which checks failed?",
            "Compare the logs from the last two attempts.",
            "Can we release now that the tests are green?",
            "Tell me the outcome and authorize shipping.",
            "Show me the previous receipt.",
            "Re-run the tests and let me know if they pass.",
            "What was the result yesterday?",
            "Are the optional jobs passing?",
        )
