"""Trace views distinguish stale decisions, missing evidence and independent agents."""

import unittest
from copy import deepcopy
from html import escape
from pathlib import Path

from premisewire import trace_network
from premisewire.network_report import render_trace

_DATA = Path(__file__).resolve().parents[1] / "examples" / "network"
_BEFORE = (_DATA / "before.pwn").read_text(encoding="utf-8")
_AFTER = (_DATA / "after.pwn").read_text(encoding="utf-8")


class NetworkReportTest(unittest.TestCase):
    def test_one_source_two_branches_one_coordinator(self):
        report = trace_network(_BEFORE, _AFTER)
        original = deepcopy(report)
        html = render_trace(report)
        self.assertEqual(report, original)
        self.assertEqual(html, render_trace(report))
        for key in ("before", "after"):
            self.assertIn(report[key]["fingerprint"], html)
        for phrase in (
            "4 of 6 recommendations need review.",
            "3 changed",
            "1 to renew",
            "2 current",
            "Both trace back to <code>build</code>",
            "Via <code>qa</code>, <code>release</code>",
            "Origin <code>build</code>",
            "Renew receipt",
            "default-src 'none'",
            "@media print",
        ):
            self.assertIn(phrase, html)
        for omitted in ("Run 28", "Lab approved", "<script", " src=", " href=", "url(", "https:"):
            self.assertNotIn(omitted, html)
        for view in ("wide", "narrow"):
            diagram = html.split(f'class="flow {view}"')[1].split("</svg>")[0]
            self.assertEqual(diagram.count('class="arrow"'), 4)
            self.assertEqual(diagram.count(">coordinator<"), 1)
            self.assertNotIn(">docs<", diagram)
        table = html.split("<tbody>")[1]
        self.assertEqual(table.count('<th scope="row">'), 6)
        self.assertLess(table.index(">build<"), table.index(">qa<"))
        self.assertLess(table.index(">release<"), table.index(">coordinator<"))

    def test_waiting_on_missing_agent_is_distinct_from_an_unknown_verdict(self):
        html = render_trace(trace_network(_BEFORE, _AFTER, unavailable=["qa"]))
        self.assertIn("2 blocked", html)
        self.assertIn("Waiting for evidence from <code>qa</code>", html)
        self.assertEqual(html.count('data-label="Now">Unavailable<'), 2)
        self.assertEqual(html.count("Waiting on <code>qa</code>"), 2)
        self.assertIn("Origin <code>build</code>", html)

        start = "network 1 example\nnode desk ready\nwire 1 visit\nsource staff ready\n"
        html = render_trace(trace_network(start, start + 'staff:1 + ready "Open"'))
        self.assertIn("One recommendation needs review.", html)
        self.assertIn('data-label="Before">Unknown<', html)
        self.assertIn('data-label="Now">Supported<', html)
        self.assertNotIn("Unavailable", html)

    def test_review_steps_only_for_earlier_positive_recommendations(self):
        html = render_trace(trace_network(_BEFORE, _AFTER))
        table = html.split("<tbody>")[1]
        self.assertEqual(table.count("Keep receipt"), 2)
        self.assertEqual(table.count("Refresh citation"), 1)
        self.assertEqual(table.count("Withdraw advice"), 3)
        missing = render_trace(trace_network(_BEFORE, _AFTER, unavailable=["build"]))
        self.assertEqual(missing.count("Request evidence"), 4)
        single = "network 1 sample\nnode desk ready\nwire 1 sample\nsource editor ready\n"
        before = single + 'editor:1 + ready "Done"\n'
        after = before + 'editor:2 + !ready "Disputed"\n'
        self.assertIn("Pause for review", render_trace(trace_network(before, after)))
        self.assertNotIn("Pause for review", render_trace(trace_network(single, after)))

    def test_replay_and_text_escaping(self):
        report = trace_network(_AFTER, _AFTER)
        label = '<i>"test" & $after</i>'
        report["after"]["name"] = label
        report["after"]["nodes"]["build"]["goal"] = label
        html = render_trace(report)
        self.assertIn("Every receipt is current.", html)
        self.assertNotIn('class="flow ', html)
        self.assertIn(escape(label), html)
        self.assertNotIn("<i>", html)

    def test_dense_network_preserves_every_decision_and_reference(self):
        def document(updated):
            names = [f"agent{i:043d}" for i in range(32)]
            lines = ["network 1 dense"]
            for i, name in enumerate(names):
                lines.append(f"node {name} ready")
                parents = names[:8] if i >= 16 else []
                lines.extend(f"use {p} as via{j}" for j, p in enumerate(parents))
                lines.extend([f"wire 1 {name}", "source desk ok"])
                body = ["ok", *(f"via{j}" for j in range(len(parents)))]
                lines.append("rule decide ready <- " + " & ".join(body))
                if updated:
                    lines.append('desk:1 + ok "Confirmed"')
            return "\n".join(lines)

        report = trace_network(document(False), document(True))
        html = render_trace(report)
        self.assertNotIn('class="flow ', html)
        self.assertIn("Local evidence changed at 32 agents.", html)
        self.assertEqual(html.count('<th scope="row">'), 32)
        self.assertEqual(html.count("<code>#01</code>"), 16)
        self.assertEqual(html.count("<code>#08</code>"), 16)
        for name in report["nodes"]:
            self.assertIn(f"<code>{name}</code>", html)
