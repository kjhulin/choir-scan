"""A staff's clef as printed, where homr misread it.

homr reads a tilted or shaded treble clef as a C clef now and then (a choral photo: the alto
staff of one line read in alto clef, every note a seventh low). The clef's shape on the page
settles it (pipeline._clef: a treble clef reaches well above and below the staff). Choral
music uses treble and bass clefs only, so a C clef where the shape is plainly treble is
changed to treble, and the notes after it are moved so they keep their place on the staff.
"""

from __future__ import annotations

from typing import Any

STEPS = "CDEFGAB"
# The note on each clef's line (rhythm token -> (step, octave))
_CLEF_NOTE = {"G": ("G", 4), "F": ("F", 3), "C": ("C", 4)}


def _index(step: str, octave: int) -> int:
    return octave * 7 + STEPS.index(step)


def _middle(clef: str) -> int | None:
    """Diatonic index of the middle staff line under a clef token like 'clef_C3'."""
    try:
        sign, line = clef[len("clef_"):][0], int(clef[len("clef_"):][1:])
    except (IndexError, ValueError):
        return None
    if sign not in _CLEF_NOTE:
        return None
    step, octave = _CLEF_NOTE[sign]
    return _index(step, octave) + (3 - line) * 2


def _move(pitch: str, shift: int) -> str:
    """A pitch like 'F3' moved `shift` diatonic steps; unchanged if it isn't a plain pitch."""
    if len(pitch) < 2 or pitch[0] not in STEPS or not pitch[1:].lstrip("-").isdigit():
        return pitch
    i = _index(pitch[0], int(pitch[1:])) + shift
    return f"{STEPS[i % 7]}{i // 7}"


_LIFT_ALTER = {"_": 0, "#": 1, "##": 2, "N": 0, "b": -1, "bb": -2}
_ALTER_LIFT = {0: "_", 1: "#", 2: "##", -1: "b", -2: "bb"}


def _key_alter(step: str, fifths: int) -> int:
    """The key signature's alteration of a step (fifths > 0 sharps, < 0 flats)."""
    if fifths > 0:
        return 1 if step in "FCGDAEB"[:fifths] else 0
    return -1 if step in "BEADGCF"[:-fifths] else 0


# homr lifts: "_" none, "N" natural, "#"/"b" etc.
def _respelled_lift(old_pitch: str, new_pitch: str, lift: str, fifths: int) -> str:
    """homr's lift is the sounding alteration; a note keeps its accidental relative to the key."""
    if lift not in _LIFT_ALTER:
        return lift
    alter = _key_alter(new_pitch[0], fifths) + _LIFT_ALTER[lift] - _key_alter(old_pitch[0], fifths)
    return _ALTER_LIFT.get(alter, lift)


def fix_first_clef(symbols: list[Any], shape: str) -> tuple[list[Any], bool]:
    """Symbols of a one-staff line whose first clef is set to treble when `shape` (the clef's
    shape on the page) is plainly treble but homr read a C clef. Notes up to the next clef
    keep their staff position. Returns (symbols, changed)."""
    if shape != "treble":
        return symbols, False
    first = next((i for i, s in enumerate(symbols) if s.rhythm.startswith("clef_")), None)
    # (only a C clef: a bass clef can look like a treble one on a tilted photo, a C clef can't)
    if first is None or not symbols[first].rhythm.startswith("clef_C"):
        return symbols, False
    old, new = _middle(symbols[first].rhythm), _middle("clef_G2")
    if old is None or new is None:
        return symbols, False
    shift = new - old
    symbols[first].rhythm = "clef_G2"
    fifths = 0
    for s in symbols:
        if s.rhythm.startswith("keySignature_"):
            fifths = int(s.rhythm[len("keySignature_"):])
            break
    for s in symbols[first + 1:]:
        if s.rhythm.startswith("clef_"):
            break
        if s.rhythm.startswith("keySignature_"):
            fifths = int(s.rhythm[len("keySignature_"):])
        if s.rhythm.startswith("note"):
            moved = _move(s.pitch, shift)
            if moved != s.pitch:
                s.lift = _respelled_lift(s.pitch, moved, s.lift, fifths)
                s.pitch = moved
    return symbols, True
