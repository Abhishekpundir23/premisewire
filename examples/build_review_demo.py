"""Create three synthetic GitHub captures for the read-only build review guide."""

import argparse
from pathlib import Path

from premisewire import canonical
from premisewire.github import capture_run


def capture(build=None, unit=None):
    finished = build is not None and unit is not None
    run = dict(
        url="https://github.com/example/checkout/actions/runs/42/attempts/1",
        databaseId=42,
        workflowDatabaseId=7,
        headSha="a" * 40,
        attempt=1,
        status="completed" if finished else "in_progress",
        conclusion=("success" if build == unit == "success" else "failure") if finished else None,
        jobs=[
            dict(
                name=name,
                databaseId=job_id,
                status="completed" if result is not None else "queued",
                conclusion=result,
            )
            for name, job_id, result in (("Build", 101, build), ("Unit", 102, unit))
        ],
    )
    return capture_run(run, run["headSha"], ["Build", "Unit"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    directory = parser.parse_args().directory
    directory.mkdir(exist_ok=True)
    files = {
        "start.json": capture(),
        "unit.json": capture(unit="success"),
        "final.json": capture(build="success", unit="success"),
    }
    if any((directory / name).exists() for name in files):
        parser.error("use a directory without existing example captures")
    for name, record in files.items():
        with (directory / name).open("xb") as output:
            output.write(canonical(record).encode() + b"\n")


if __name__ == "__main__":
    main()
