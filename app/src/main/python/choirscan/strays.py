"""Notes homr put on the wrong staff of a grand staff.

The transformer sometimes writes one note of a lower-staff chord as an upper-staff note.
When the upper staff rests in that bar (Let It Snow's pickup: the sopranos and altos have
a quarter rest, the tenors and basses "D. C#"), the stray note makes the soprano sing a
note that isn't there, and makes the upper staff longer than the bar.

In a bar where the upper staff has only rests apart from notes that sound in a chord with
lower-staff notes, and those notes make the upper staff longer than the lower one (which
its rests alone fill), they go back to the lower staff.
"""

from __future__ import annotations

import copy
from fractions import Fraction

from homr import triplet_restoration as tr
from homr.transformer.vocabulary import EncodedSymbol


def _staff(position: str) -> str:
    return "lower" if position.startswith("lower") else "upper"


def _length(measure: tr.Measure, keep) -> Fraction:  # noqa: ANN001
    chords = [[n for n in chord if keep(n)] for chord in measure]
    chords = [c for c in chords if c]
    return max((end for _, notes in tr._play(chords) for _, end in notes), default=Fraction(0))


def move_strays(symbols: list[EncodedSymbol]) -> tuple[list[EncodedSymbol], int]:
    """Returns the symbols with stray upper-staff notes moved to the lower staff, and how many."""
    if not any(_staff(s.position) == "lower" for s in symbols if s.rhythm.startswith("note")):
        return symbols, 0
    moved: set[int] = set()
    for measure in tr._split_into_measures(symbols):
        upper_notes = [
            index for chord in measure for voice, _, index in chord
            if _staff(voice) == "upper" and symbols[index].rhythm.startswith("note")
        ]
        if not upper_notes:
            continue
        shared = all(
            any(_staff(v) == "lower" for v, _, _ in chord)
            for chord in measure
            if any(index in upper_notes for _, _, index in chord)
        )
        if not shared:
            continue
        lower = _length(measure, lambda n: _staff(n[0]) == "lower")
        upper = _length(measure, lambda n: _staff(n[0]) == "upper")
        rests_only = _length(measure, lambda n: _staff(n[0]) == "upper" and n[2] not in upper_notes)
        if lower > 0 and rests_only == lower and upper > lower:
            moved.update(upper_notes)
    if not moved:
        return symbols, 0
    out = []
    for i, s in enumerate(symbols):
        if i in moved:
            s = copy.copy(s)
            s.position = "lower"
        out.append(s)
    return out, len(moved)
