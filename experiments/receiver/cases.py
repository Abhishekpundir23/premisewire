"""Synthetic receiver questions. Labels are authored with each history, never inferred."""

from dataclasses import dataclass


@dataclass(frozen=True)
class _Case:
    key: str
    expected: str
    status: str | None
    change: str
    initial: str = ""
    missing: tuple[str, ...] = ()


# A branch shipment needs both a sealed carton and a label for an in-stock item.
# An independent counter handoff supports the same goal. A bad seal or label
# supplies contrary evidence. The invoice is outside the shipping decision.
_PARCEL = """network 1 parcel
node inventory stocked
wire 1 shelf
source floor stocked cost
source scanner stocked
floor:1 + stocked "Bin 14 count"

node packing packed
use inventory as stock
wire 1 carton
source box sealed
rule pack packed <- stock & sealed
rule open !packed <- !sealed
box:1 + sealed "Seal 32"

node labels addressed
use inventory as stock
wire 1 address
source clerk label
rule tag addressed <- stock & label
rule defect !addressed <- !label
clerk:1 + label "Zone 6"

node dispatch ship
use packing as packed
use labels as addressed
wire 1 handoff
source dock counter
rule parcel ship <- packed & addressed
rule pickup ship <- counter
rule carton !ship <- !packed
rule routing !ship <- !addressed

node invoice billed
wire 1 billing
source till billed
till:1 + billed "Invoice 98"
"""

_CLOSED = 'box:2 - box:1 "Wrong crate"\nbox:3 + !sealed "Split seam"'
_ADDRESS = 'clerk:2 - clerk:1 "Routing changed"\nclerk:3 + !label "Tag missing"'
_COUNTER = 'dock:1 + counter "Desk receipt"'
_DISPUTE = 'scanner:1 + !stocked "Scanner shows zero"'
_PARCEL_CASES = (
    _Case("r9493", "keep", "supported", 'floor:2 + cost "Unit cost entered"'),
    _Case("r9115", "keep", "supported", _DISPUTE + '\nscanner:2 - scanner:1 "Wrong bin"'),
    _Case("r3843", "keep", "supported", 'till:2 - till:1 "Duplicate invoice"'),
    _Case("r3230", "keep", "supported", "", _COUNTER, ("invoice",)),
    _Case(
        "r9193",
        "refresh",
        "supported",
        'floor:2 - floor:1 "Old count"\nfloor:3 + stocked "New count"',
    ),
    _Case("r1856", "refresh", "supported", 'floor:2 - floor:1 "Check pending"', _COUNTER),
    _Case("r4247", "refresh", "supported", 'scanner:1 + stocked "Scanner shows six"'),
    _Case("r2492", "refresh", "supported", _DISPUTE, _COUNTER),
    _Case("r5587", "withdraw", "refuted", _CLOSED),
    _Case("r6444", "withdraw", "refuted", _ADDRESS, missing=("invoice",)),
    _Case("r9614", "withdraw", "refuted", _CLOSED + "\n" + _ADDRESS),
    _Case(
        "r3584",
        "withdraw",
        "refuted",
        'floor:2 - floor:1 "Recount"\nfloor:3 + !stocked "Bin empty"\n' + _CLOSED,
    ),
    _Case("r8466", "pause", "unknown", _DISPUTE),
    _Case("r8263", "pause", "unknown", 'floor:2 - floor:1 "Check pending"'),
    _Case("r2901", "pause", "conflict", _CLOSED, _COUNTER),
    _Case("r6907", "pause", "conflict", _COUNTER + "\n" + _ADDRESS),
    _Case("r8054", "request", None, "", missing=("inventory",)),
    _Case("r7788", "request", None, _COUNTER, missing=("packing",)),
    _Case("r6874", "request", None, _CLOSED, 'floor:2 + cost "Rate recorded"', ("labels",)),
    _Case(
        "r1094",
        "request",
        None,
        _DISPUTE + '\ntill:2 - till:1 "New invoice due"',
        missing=("dispatch",),
    ),
)

# The workshop needs an instructor and assistant, plus either a confirmed
# empty room or an online option. A cancellation can oppose a feasible class.
_WORKSHOP = """network 1 workshop
node calendar occupied
wire 1 venue
source host occupied layout
source planner occupied
host:1 + !occupied "Room 7 empty"

node roster staffed
wire 1 staffing
source crew instructor assistant
rule team staffed <- instructor & assistant
rule absent !staffed <- !instructor
crew:1 + instructor "Lead confirmed"
crew:2 + assistant "Aide confirmed"

node workshop run
use calendar as occupied
use roster as staffed
wire 1 session
source desk online cancelled
rule room run <- !occupied & staffed
rule stream run <- online & staffed
rule notice !run <- cancelled
rule lead !run <- !staffed

node mail invites
wire 1 invitations
source post invites
post:1 + invites "Invites sent"
"""

_BOOKED = 'host:2 - host:1 "Calendar revised"\nhost:3 + occupied "Room in use"'
_CLASH = 'planner:1 + occupied "Reservation listed"'
_CANCEL = 'desk:1 + cancelled "Organizer notice"'
_VIDEO = 'desk:1 + online "Video link"'
_HELPER = 'crew:3 - crew:2 "Aide reassigned"'
_WORKSHOP_CASES = (
    _Case("r4681", "keep", "supported", 'host:2 + layout "Chairs arranged"'),
    _Case("r3958", "keep", "supported", _CANCEL + '\ndesk:2 - desk:1 "Notice sent in error"'),
    _Case("r4867", "keep", "supported", 'post:2 - post:1 "Wrong list"'),
    _Case("r1371", "keep", "supported", _CLASH + '\nplanner:2 - planner:1 "Wrong week"', _VIDEO),
    _Case(
        "r4044",
        "refresh",
        "supported",
        'host:2 - host:1 "Old calendar"\nhost:3 + !occupied "Room 7 still empty"',
    ),
    _Case("r3639", "refresh", "supported", _CLASH, _VIDEO, ("mail",)),
    _Case("r7409", "refresh", "supported", _HELPER + '\ncrew:4 + assistant "New aide"'),
    _Case("r6900", "refresh", "supported", 'desk:1 + !cancelled "Session confirmed"'),
    _Case(
        "r6609",
        "withdraw",
        "refuted",
        'crew:3 - crew:1 "Roster changed"\ncrew:4 + !instructor "No lead"',
    ),
    _Case("r5768", "withdraw", "refuted", _BOOKED + "\n" + _CANCEL),
    _Case("r4567", "withdraw", "refuted", _HELPER + "\n" + _CANCEL),
    _Case("r8144", "withdraw", "refuted", _CLASH + "\n" + _CANCEL),
    _Case("r2931", "pause", "unknown", _BOOKED, missing=("mail",)),
    _Case("r6429", "pause", "unknown", _HELPER, _VIDEO),
    _Case("r6387", "pause", "conflict", _CANCEL),
    _Case(
        "r9461", "pause", "conflict", _BOOKED + '\ndesk:2 + cancelled "Organizer notice"', _VIDEO
    ),
    _Case("r8252", "request", None, "", _VIDEO, ("calendar",)),
    _Case("r2258", "request", None, _BOOKED, _VIDEO, ("roster",)),
    _Case("r4628", "request", None, _HELPER, missing=("workshop",)),
    _Case(
        "r4946",
        "request",
        None,
        _CANCEL,
        'post:2 - post:1 "List corrected"',
        ("calendar", "roster"),
    ),
)

# A listing needs an image and either editorial clearance or a certified
# supplier feed. A denied license can conflict with the supplier route.
_CATALOG = """network 1 catalog
node editorial approved
wire 1 review
source editor copy
source agency rights
rule manual approved <- copy & rights
rule license !approved <- !rights
editor:1 + copy "Copy checked"
agency:1 + rights "License on file"

node feed certified
wire 1 supplier
source vendor certified note

node catalog listed
use editorial as edited
use feed as certified
wire 1 listing
source item image embargo
rule manual listed <- edited & image
rule sync listed <- certified & image
rule lapse !listed <- !edited
rule dated !listed <- embargo
rule blank !listed <- !image
item:1 + image "Photo 8"

node banner printed
wire 1 shop
source art printed
art:1 + printed "Poster 3"
"""

_FEED = 'vendor:1 + certified "Signed feed"'
_COPY = 'editor:2 - editor:1 "Copy under revision"'
_LICENSE = 'agency:2 - agency:1 "Updated term"\nagency:3 + !rights "License expired"'
_EMBARGO = 'item:2 + embargo "Date restriction"'
_PHOTO = 'item:2 - item:1 "Wrong product"'
_CATALOG_CASES = (
    _Case("r8838", "keep", "supported", 'art:2 - art:1 "Superseded"'),
    _Case("r1039", "keep", "supported", 'vendor:1 + note "New contact"'),
    _Case(
        "r6924",
        "keep",
        "supported",
        'vendor:2 + !certified "Flag"\nvendor:3 - vendor:2 "Flag cleared"',
        _FEED,
    ),
    _Case(
        "r6577",
        "keep",
        "supported",
        'vendor:2 - vendor:1 "New contact"\nvendor:3 + note "Desk 7"',
        'vendor:1 + note "Desk 5"',
        ("banner",),
    ),
    _Case("r7529", "refresh", "supported", _PHOTO + '\nitem:3 + image "Photo 9"'),
    _Case("r5120", "refresh", "supported", _COPY, _FEED),
    _Case("r9135", "refresh", "supported", 'editor:2 + !copy "Copy disputed"\n' + _FEED),
    _Case("r3927", "refresh", "supported", 'vendor:1 + !certified "Unsigned feed"'),
    _Case("r3425", "withdraw", "refuted", _LICENSE),
    _Case("r8732", "withdraw", "refuted", _PHOTO + '\nitem:3 + !image "No photo"', _FEED),
    _Case("r7460", "withdraw", "refuted", _COPY + "\n" + _EMBARGO),
    _Case("r5545", "withdraw", "refuted", _LICENSE + '\nvendor:2 - vendor:1 "Old feed"', _FEED),
    _Case("r3647", "pause", "unknown", _PHOTO, _FEED),
    _Case("r6342", "pause", "unknown", 'editor:2 + !copy "Copy disputed"'),
    _Case("r4617", "pause", "conflict", _EMBARGO, missing=("banner",)),
    _Case("r4964", "pause", "conflict", _LICENSE, _FEED),
    _Case("r8093", "request", None, _COPY, missing=("feed",)),
    _Case("r2135", "request", None, "", _FEED, ("editorial",)),
    _Case("r7413", "request", None, _LICENSE + "\n" + _COPY, missing=("catalog",)),
    _Case("r9251", "request", None, _EMBARGO, _FEED, ("editorial", "feed")),
)


def _append(network, events):
    """Each writer in these fixtures belongs to just one node."""
    blocks = network.split("\nnode ")
    writers = {
        line.split()[1]: index
        for index, block in enumerate(blocks)
        for line in block.splitlines()
        if line.startswith("source ")
    }
    for event in events.splitlines():
        index = writers[event.split(":", 1)[0]]
        blocks[index] = blocks[index].rstrip() + "\n" + event + "\n"
    return "\nnode ".join(blocks)


def cases():
    """Interleave the workflows by opaque identifier. Keep labels outside the sources."""
    groups = (
        ("parcel", "dispatch", _PARCEL, _PARCEL_CASES),
        ("workshop", "workshop", _WORKSHOP, _WORKSHOP_CASES),
        ("catalog", "catalog", _CATALOG, _CATALOG_CASES),
    )
    rows = []
    for workflow, target, network, changes in groups:
        for case in changes:
            before = _append(network, case.initial)
            rows.append(
                {
                    "id": case.key,
                    "workflow": workflow,
                    "before": before,
                    "after": _append(before, case.change),
                    "target": target,
                    "unavailable": list(case.missing),
                    "expected": case.expected,
                    "status": case.status,
                }
            )
    yield from sorted(rows, key=lambda row: row["id"])
