"""Generate a standalone replay of two QA replies arriving in reverse order."""

from pathlib import Path

from premisewire import canonical, issue_reply, verify_reply

_HERE = Path(__file__).parent


def records():
    """Keep the original request and reviewed sources fixed as each reply is checked."""
    base = (_HERE / "network/before.pwn").read_text(encoding="utf-8")
    failed = (_HERE / "network/after.pwn").read_text(encoding="utf-8")
    passed = (_HERE / "network/latest.pwn").read_text(encoding="utf-8")
    noted = passed.replace("\nnode qa ", '\nci:6 + notes "Build artifacts archived"\n\nnode qa ', 1)
    reviews = {"qa-29": failed, "qa-30": passed}
    replies = {key: issue_reply(base, source, "qa", request=key) for key, source in reviews.items()}

    def event(key, latest, title, message, unavailable=()):
        result = verify_reply(
            canonical(replies[key]).encode(),
            "qa",
            request=key,
            before=base,
            reviewed=reviews[key],
            latest=latest,
            unavailable=unavailable,
        )
        return {"title": title, "message": message, "reply": replies[key], "check": result}

    return [
        event(
            "qa-30",
            passed,
            "Newer reply arrives",
            "Run 30 passed. The first reply to arrive cites that exact evidence. "
            "QA can use it to refresh its original citation from run 28.",
        ),
        event(
            "qa-29",
            passed,
            "Older reply arrives",
            "The late reply cites failed run 29. Run 30 replaced that evidence. "
            "Both replies suggest the same step, but QA needs the newer citation.",
        ),
        event(
            "qa-30",
            noted,
            "A note is added",
            "An archive note changes the network snapshot. The QA decision does not "
            "depend on that note, so the run 30 reply still holds.",
        ),
        event(
            "qa-30",
            noted,
            "Build goes offline",
            "QA still has a device pass, but its rules also depend on the build. "
            "Ask for a fresh build report before relying on either reply.",
            unavailable=["build"],
        ),
        event(
            "qa-30",
            noted,
            "Build returns",
            "The build service confirms the same evidence. The receiver can check "
            "the run 30 reply again and its receipt still matches.",
        ),
    ]


def render():
    template = (_HERE / "late_replies.html").read_text(encoding="utf-8")
    return template.replace("__EVENTS__", canonical(records()).replace("<", "\\u003c"))


if __name__ == "__main__":
    print(render())
