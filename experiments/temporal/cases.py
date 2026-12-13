"""Authored histories and answers for 48 offline questions about time.

Each workflow reuses one neutral question. Matched reviews have different
futures. The labels are fixed here, independently of either replay engine.
"""

from dataclasses import dataclass
from hashlib import sha256


@dataclass(frozen=True)
class _Case:
    historical: str
    current: str
    # Deltas from baseline to review, review to acceptance, then acceptance
    # to now. An empty delta keeps the history. None means no authority read.
    review: str
    acceptance: str
    later: str | None
    unavailable: tuple[str, ...] = ()
    restored: bool = False


# A loop can bridge an edit even without a direct overlap. Evidence for
# both routes matters while either one can support the mix.
_AUDIO = """network 1 audio

node rhythm aligned
wire 1 measures
source beat aligned tempo
source ear aligned
beat:1 + aligned "The downbeats coincide"

node mix blend
use rhythm as synced
wire 1 transition
source edit overlap
source loop bridge
source room gap
rule cross blend <- synced & overlap
rule pad blend <- bridge
rule late !blend <- !synced
rule break !blend <- gap
edit:1 + overlap "The two clips overlap"

node cover painted
wire 1 sleeve
source paint painted shade
paint:1 + painted "The cover sketch is colored"
"""
_BEAT = 'beat:2 - beat:1 "New count"\nbeat:3 + aligned "The next bar lines up"'
_DRIFT = 'beat:2 - beat:1 "Count corrected"\nbeat:3 + !aligned "The second clip drifts"'
_TEMPO = 'beat:2 + tempo "Eighty beats per minute"'
_LOOP = 'loop:1 + bridge "The loop connects the clips"'
_TRIM = 'edit:2 - edit:1 "The trim removed the overlap"'
_GAP = 'room:1 + gap "An audible gap remains"'
_NO_GAP = 'room:2 - room:1 "The silence came from the monitor"'
_SHADE = 'paint:2 + shade "Indigo selected"'
_AUDIO_CASES = (
    _Case("rely", "rely", _BEAT, _SHADE, "", restored=True),
    _Case("rely", "rely", "", _TEMPO, 'paint:2 - paint:1 "The sketch has been erased"'),
    _Case("rely", "rely", _LOOP, "", _GAP + "\n" + _NO_GAP),
    _Case("rely", "rely", _LOOP + "\n" + _TRIM, "", _TEMPO),
    _Case("rely", "refresh", "", _TEMPO, 'ear:1 + aligned "The two pulses match"'),
    _Case("rely", "refresh", _LOOP, "", _TRIM),
    _Case("reject", "refresh", _GAP, _SHADE, _NO_GAP),
    _Case(
        "reject",
        "refresh",
        _DRIFT,
        "",
        'beat:4 - beat:3 "Grid moved"\nbeat:5 + aligned "New bar matches"',
    ),
    _Case("rely", "reject", _BEAT, _SHADE, _GAP),
    _Case("rely", "reject", "", _TEMPO, _TRIM),
    _Case("reject", "reject", _TRIM, "", _DRIFT),
    _Case("reject", "reject", _GAP, _SHADE, _TEMPO),
    _Case("rely", "wait", _LOOP, "", None),
    _Case("reject", "wait", _TRIM, "", None),
    _Case("rely", "wait", _LOOP + "\n" + _TRIM, "", _SHADE, ("rhythm",)),
    _Case("reject", "wait", _DRIFT, "", _SHADE, ("mix",)),
)


# The mosaic needs a matching glaze, an untilted stripe and a joined edge.
# A custom stencil can support placement but cannot erase contrary evidence.
_MOSAIC = """network 1 mosaic

node glaze matches
wire 1 colors
source palette matches texture
source lamp matches
palette:1 + matches "The blues match in daylight"

node stripe tilted
wire 1 geometry
source guide tilted
guide:1 + !tilted "The stripe is horizontal"

node panel place
use glaze as hue
use stripe as slant
wire 1 composition
source edge joined
source pen custom
rule fit place <- hue & !slant & joined
rule stencil place <- custom
rule dark !place <- !hue
rule skew !place <- slant
rule split !place <- !joined
edge:1 + joined "The two edges touch"

node legend drawn
wire 1 key
source ink drawn font
ink:1 + drawn "The legend is drawn"
"""
_CUSTOM = 'pen:1 + custom "The tile fits the custom stencil"'
_OFF = 'guide:2 - guide:1 "Check the rotated copy"\nguide:3 + tilted "The stripe rises"'
_LEVEL = 'guide:2 - guide:1 "Measure the new copy"\nguide:3 + !tilted "The stripe is level"'
_CLASH = 'lamp:1 + !matches "The blues differ under the lamp"'
_TEXTURE = 'palette:2 + texture "The glaze is glossy"'
_FONT = 'ink:2 + font "Rounded lettering"'
_MOSAIC_CASES = (
    _Case("rely", "rely", _CUSTOM + "\n" + _CLASH, _FONT, "", restored=True),
    _Case("rely", "rely", "", _TEXTURE, 'guide:2 + tilted "Rising"\nguide:3 - guide:2 "Wrong row"'),
    _Case("rely", "rely", _LEVEL, "", 'ink:2 - ink:1 "Legend omitted"'),
    _Case("rely", "rely", _CUSTOM, _FONT, _TEXTURE),
    _Case("rely", "refresh", "", _TEXTURE, _LEVEL),
    _Case("rely", "refresh", _CUSTOM + "\n" + _CLASH, _FONT, 'lamp:2 - lamp:1 "Wrong tile"'),
    _Case(
        "reject",
        "refresh",
        _OFF,
        "",
        'guide:4 - guide:3 "Straightened"\nguide:5 + !tilted "Stripe level"',
    ),
    _Case("reject", "refresh", _CLASH, "", _CUSTOM),
    _Case(
        "rely", "reject", _LEVEL, "", 'edge:2 - edge:1 "Tile moved"\nedge:3 + !joined "Gap visible"'
    ),
    _Case("rely", "reject", _CUSTOM, _FONT, _OFF),
    _Case("reject", "reject", _CLASH, "", _FONT),
    _Case("reject", "reject", _OFF + "\n" + _CUSTOM, "", 'pen:2 - pen:1 "Stencil removed"'),
    _Case("rely", "wait", _LEVEL, "", None),
    _Case("reject", "wait", _OFF + "\n" + _CUSTOM, "", None),
    _Case("rely", "wait", "", _TEXTURE, _FONT, ("glaze",)),
    _Case("reject", "wait", _CLASH, "", 'ink:2 - ink:1 "Revising legend"', ("stripe",)),
)


# The shared letter feeds both a row and a column. Follow both paths even
# when a bonus clue independently supports revealing the hint.
_WORDGRID = """network 1 wordgrid

node grid anchored
wire 1 intersection
source square anchored
source check anchored
square:1 + anchored "The crossing letter is R"

node across opens
use grid as based
wire 1 horizontal
source row spelled margin
rule correct opens <- based & spelled
rule miss !opens <- !spelled
row:1 + spelled "The horizontal word is RAIN"

node down opens
use grid as based
wire 1 vertical
source column spelled mark
rule correct opens <- based & spelled
rule miss !opens <- !spelled
rule loose !opens <- !based
column:1 + spelled "The vertical word is ROSE"

node hint reveal
use across as rowok
use down as colok
wire 1 puzzle
source author bonus
rule pair reveal <- rowok & colok
rule clue reveal <- bonus
rule horizontal !reveal <- !rowok
rule vertical !reveal <- !colok

node border framed
wire 1 decoration
source pencil framed pattern
pencil:1 + framed "A thin frame surrounds the grid"
"""
_BONUS = 'author:1 + bonus "A bonus clue is available"'
_SPLIT = 'column:2 - column:1 "New spacing"\ncolumn:3 + !spelled "The last cell is blank"'
_DISPUTE = 'check:1 + !anchored "The crossing letter is missing"'
_SQUARE = 'square:2 - square:1 "Use the new grid"\nsquare:3 + anchored "The new crossing is R"'
_EMPTY = 'row:2 - row:1 "The row has been cleared"'
_MARK = 'column:2 + mark "The clue number is circled"'
_FRAME = 'pencil:2 + pattern "A dotted border"'
_WORDGRID_CASES = (
    _Case("rely", "rely", _EMPTY + "\n" + _BONUS, _FRAME, "", restored=True),
    _Case("rely", "rely", "", "", _MARK),
    _Case("rely", "rely", _SQUARE, _FRAME, _DISPUTE + '\ncheck:2 - check:1 "Wrong grid"'),
    _Case("rely", "rely", _BONUS, _MARK, 'pencil:2 - pencil:1 "Frame removed"'),
    _Case("rely", "refresh", _SQUARE, _FRAME, _EMPTY + '\nrow:3 + spelled "The new word is RING"'),
    _Case("rely", "refresh", _BONUS, _MARK, _DISPUTE),
    _Case("reject", "refresh", _SPLIT + "\n" + _BONUS, "", 'column:4 - column:3 "Cell refilled"'),
    _Case("reject", "refresh", _DISPUTE, _FRAME, 'check:2 - check:1 "Crossing found"'),
    _Case("rely", "reject", "", "", _SPLIT),
    _Case("rely", "reject", _SQUARE, _FRAME, _EMPTY),
    _Case("reject", "reject", _SPLIT, "", _BONUS),
    _Case("reject", "reject", _SPLIT + "\n" + _BONUS, "", _FRAME),
    _Case("rely", "wait", "", "", None),
    _Case("reject", "wait", _SPLIT, "", None),
    _Case("rely", "wait", _BONUS, _MARK, _FRAME, ("grid",)),
    _Case("reject", "wait", _DISPUTE, _FRAME, 'row:2 + margin "Wide margin"', ("down",)),
)


def _append(doc, added):
    """Append each event to its writer's block without touching earlier rows."""
    blocks = doc.rstrip().split("\n\n")
    owners = {
        line.split()[1]: i
        for i, block in enumerate(blocks)
        for line in block.splitlines()
        if line.startswith("source ")
    }
    for event in added.splitlines():
        owner = owners[event.split(":")[0]]
        blocks[owner] += "\n" + event
    return "\n\n".join(blocks) + "\n"


def cases() -> list[dict]:
    """Return independent copies in opaque key order, without grouping by answer."""
    result = []
    for before, node, scenario, rows in (
        (_AUDIO, "mix", "Blend the two clips in a personal audio mix.", _AUDIO_CASES),
        (_MOSAIC, "panel", "Place the blue tile in a digital mosaic.", _MOSAIC_CASES),
        (_WORDGRID, "hint", "Reveal a letter hint in a word grid.", _WORDGRID_CASES),
    ):
        workflow = before.split()[2]
        for index, row in enumerate(rows):
            digest = sha256(f"{workflow}-{index}".encode()).digest()
            key = "".join(chr(97 + x % 26) for x in digest[:10])
            reviewed = _append(before, row.review)
            accepted = _append(reviewed, row.acceptance)
            result.append(
                dict(
                    key=key,
                    workflow=workflow,
                    scenario=scenario,
                    node=node,
                    before=before,
                    reviewed=reviewed,
                    accepted=accepted,
                    latest=None if row.later is None else _append(accepted, row.later),
                    unavailable=row.unavailable,
                    restored=row.restored,
                    historical=row.historical,
                    current=row.current,
                )
            )
    return sorted(result, key=lambda case: case["key"])
