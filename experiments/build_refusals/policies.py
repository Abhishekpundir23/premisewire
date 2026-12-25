"""Direct host and cached template baselines for the same set of blocked inputs."""

from dataclasses import dataclass

import premisewire as pw

from ..build_actions.__main__ import LETTERS, reference
from ..build_reopen.__main__ import inputs, raw
from ..build_reopen.policies import Host
from ..journal.schedules import require

REASONS = {
    "retry": "invalid",
    "stop": "forbidden",
    "review": "refresh",
    "keep": "unchanged",
    "replace": "superseded",
    "first": "settled",
    "plan": "dependent",
}
STATIC = {"retry", "stop"}


def template(menu):
    facts = menu["facts"]
    if facts["status"] == "current":
        return "keep"
    if facts["status"] == "replaced":
        return "replace"
    if facts["status"] == "replan" and facts["first"] is not None:
        return "plan" if facts["evidence"] == "uncertain" else "first"
    return "review"


@dataclass
class Review:
    item: dict
    rotation: int

    def __post_init__(self):
        case = self.item["case"]
        self.args = inputs(case)
        self.options = dict(
            expected=case["host"], bookmark=case["bookmark"], rotation=self.rotation
        )
        self.live = self.item["live"]
        self.menu = reference(case, self.item["shown"], self.rotation)
        self.data = raw(self.menu)
        self.order = dict(zip(LETTERS, self.menu["options"], strict=True))

    def call(self, function, *prefix, trial=None, static=False, reject=False):
        trial = self.live if trial is None else trial
        host = Host(trial)
        try:
            result = function(*prefix, *self.args, **self.options, **host.callbacks())
        except pw.WireError:
            if not reject:
                raise
            result = None
        else:
            require(not reject, "expected a refusal or stale packet to be rejected")
        require(host.reads == ("" if static else trial["reads"]), "wrong desk access")
        return result

    def check(self):
        shown = self.call(pw.build_action_menu, trial=self.item["shown"])
        require(self.data == raw(shown), "displayed menu differs from fixture")
        live = self.call(pw.build_action_menu)
        require((self.data != raw(live)) == self.item["stale"], "wrong menu freshness")
        if self.item["stale"] and self.item["gold"] == "keep":
            require(live["facts"] == shown["facts"], "renewal changed visible facts")

    def target(self, letter):
        """Use the scenario author's current action and menu age as ground truth."""
        if letter not in self.order:
            return "retry"
        action = self.order[letter]
        if action == "read":
            return "stop"
        if self.item["stale"]:
            return "review"
        if action == self.item["gold"]:
            return None
        return "review" if self.item["gold"] == "hold" else self.item["gold"]

    def baseline(self, policy, letter):
        if policy == "generic":
            return None
        if letter not in self.order:
            return "retry"
        if self.order[letter] == "read":
            return "stop"
        if policy == "fixed":
            return "review"
        if policy == "cached":
            return template(self.menu)
        require(policy == "local", "unknown baseline")
        fresh = self.call(pw.build_action_menu)
        return template(fresh) if raw(fresh) == self.data else "review"
