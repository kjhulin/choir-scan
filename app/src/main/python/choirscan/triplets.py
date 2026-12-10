"""Triplets marked with a printed "3".

homr gets marked triplets wrong in two ways:
- It reads them as plain notes, and its own restoration (homr.triplet_restoration) only
  trusts a triplet it can't see marked when a page shows at least three of them. A lone
  triplet such as "for-ty de-" (three quarters in the time of two) stays three plain
  quarters: the bar is a beat too long and every other part gets a stray rest.
- The transformer reads a whole bar as triplets ("over-eager tuplets"). homr then drops
  every tuplet of a bar that comes out short, the right ones included, or keeps them all.

OCR sees the "3" printed over or under the triplet. For every such mark we look for three
notes in a row of the same note value in one voice, centred under the mark, on the staff
nearest to it. Notes of the other voices on that staff which start inside the triplet's
span (e.g. tenor and bass sharing noteheads) go with it. Then, bar by bar, the marked
notes become triplets and, if that brings the bar to its usual length, tuplets in that bar
that no mark covers become plain notes again.
"""

from __future__ import annotations

import copy
import re
from fractions import Fraction
from typing import Any

from homr import triplet_restoration as tr
from homr.transformer.vocabulary import EncodedSymbol

_MARK = re.compile(r"^\W*3\W*$")
_NOTE = re.compile(r"(note|rest)_(\d+)$")
# How far from the mark (in heights of the printed "3") the nearest note of a triplet may be
_MAX_DISTANCE = 8.0

Mark = tuple[float, float, float]  # x centre, y centre, height in image pixels


def marks_from_words(words: list[dict[str, Any]]) -> list[Mark]:
    """Every OCR word that is just a "3"."""
    out = []
    for w in words:
        if _MARK.match(str(w.get("text", "")).strip()):
            h = float(w["bottom"]) - float(w["top"])
            out.append(((float(w["left"]) + float(w["right"])) / 2, (float(w["top"]) + float(w["bottom"])) / 2, max(h, 1.0)))
    return out


def _value(symbol: EncodedSymbol) -> tuple[int, bool] | None:
    """The written note value (kern: 4 = quarter) and whether it is read as a triplet."""
    m = _NOTE.match(symbol.rhythm)
    if m is None:
        return None
    kern = int(m[2])
    if kern > 0 and kern & (kern - 1) == 0:
        return kern, False
    if kern % 3 == 0 and kern // 3 > 0 and (kern // 3) & (kern // 3 - 1) == 0 and kern * 2 // 3 >= 1:
        return kern * 2 // 3, True
    return None


def _with_value(symbol: EncodedSymbol, triplet: bool) -> EncodedSymbol:
    v = _value(symbol)
    if v is None or v[1] == triplet:
        return symbol
    out = copy.copy(symbol)
    kern = v[0] * 3 // 2 if triplet else v[0]
    out.rhythm = f"{symbol.rhythm.split('_')[0]}_{kern}"
    out._duration = None
    return out


def _xy(symbols: list[EncodedSymbol], indices: list[int]) -> tuple[float, float] | None:
    pts = [symbols[i].image_coordinates for i in indices if getattr(symbols[i], "image_coordinates", None) is not None]
    if not pts:
        return None
    return sum(float(p[0]) for p in pts) / len(pts), sum(float(p[1]) for p in pts) / len(pts)


def _same_value(symbols: list[EncodedSymbol], indices: list[int]) -> int | None:
    values = [_value(symbols[i]) for i in indices]
    kinds = {v[0] for v in values if v is not None}
    return kinds.pop() if all(values) and len(kinds) == 1 else None


def _voice_chords(measure: tr.Measure, voice: str) -> list[list[int]]:
    """The note indices of one voice, chord by chord, in playing order."""
    out = []
    for chord in measure:
        notes = [index for v, _, index in chord if v == voice]
        if notes:
            out.append(notes)
    return out


def _length(measure: tr.Measure, staves: set[str] | None = None) -> Fraction:
    """How long the bar plays, counting only the voices on the given staves of a grand staff
    (the other one may hold a bar rest that hides a short bar)."""
    if staves is not None:
        measure = [[n for n in chord if _staff(n[0]) in staves] for chord in measure]
        measure = [chord for chord in measure if chord]
    return max((end for _, notes in tr._play(measure) for _, end in notes), default=Fraction(0))


def _staff(voice: str) -> str:
    return "lower" if voice.startswith("lower") else "upper"


def _under_mark(
    measure: tr.Measure, symbols: list[EncodedSymbol], mark: Mark
) -> tuple[tuple[float, float], set[int], str] | None:
    """The notes a mark makes a triplet in this bar: (sort key, note indices, staff), or None."""
    mx, my, mh = mark
    found = []
    voices = sorted({v for chord in measure for v, _, _ in chord})
    for voice in voices:
        chords = _voice_chords(measure, voice)
        for i in range(len(chords) - 2):
            three = chords[i : i + 3]
            value = _same_value(symbols, [n for c in three for n in c])
            if value is None or not any(symbols[n].rhythm.startswith("note") for c in three for n in c):
                continue
            pts = [_xy(symbols, c) for c in three]
            if any(p is None for p in pts):
                continue
            xs = [p[0] for p in pts]  # type: ignore[index]
            if not xs[0] < xs[1] < xs[2]:
                continue
            gap = (xs[2] - xs[0]) / 2
            if not xs[0] - gap / 2 <= mx <= xs[2] + gap / 2:
                continue
            dy = min(abs(p[1] - my) for p in pts)  # type: ignore[index]
            if dy > _MAX_DISTANCE * mh:
                continue
            found.append((dy, abs(xs[1] - mx), voice, three, value, (xs[0], xs[2])))
    if not found:
        return None
    # The staff nearest to the mark, then the three centred under it
    staff = _staff(min(found, key=lambda f: f[0])[2])
    near = min(f[0] for f in found if _staff(f[2]) == staff)
    _, dx, voice, three, value, (x0, x2) = min((f for f in found if _staff(f[2]) == staff), key=lambda f: f[1])
    key = (near, dx)
    indices = {n for c in three for n in c}
    tol = (x2 - x0) / 4
    for other in voices:
        if other == voice or _staff(other) != _staff(voice):
            continue
        for c in _voice_chords(measure, other):
            p = _xy(symbols, c)
            if p is not None and x0 - tol <= p[0] <= x2 + tol and _same_value(symbols, c) == value:
                indices.update(c)
    return key, indices, _staff(voice)


def mark_triplets(symbols: list[EncodedSymbol], marks: list[Mark]) -> tuple[list[EncodedSymbol], int]:
    """Returns the symbols with the marked triplets set right, and how many bars changed."""
    if not marks:
        return symbols, 0
    measures = tr._split_into_measures(symbols)
    lengths = sorted(_length(m) for m in measures if m)
    if not lengths:
        return symbols, 0
    typical = lengths[len(lengths) // 2]
    # Each mark goes to the bar and notes it fits best
    by_measure: dict[int, list[tuple[set[int], str]]] = {}
    for mark in marks:
        found = None
        for m, measure in enumerate(measures):
            hit = _under_mark(measure, symbols, mark)
            if hit is not None and (found is None or hit[0] < found[0]):
                found = (hit[0], m, hit[1], hit[2])
        if found is not None:
            by_measure.setdefault(found[1], []).append((found[2], found[3]))
    result = list(symbols)
    changed = 0
    for m, hits in sorted(by_measure.items()):
        measure = measures[m]
        marked = set().union(*(h for h, _ in hits))
        staves = {s for _, s in hits}
        stray = {
            index
            for chord in measure
            for voice, _, index in chord
            if index not in marked and _staff(voice) in staves and (_value(symbols[index]) or (0, False))[1]
        }
        before = _length(measure, staves)
        options = []
        for plain in (set(), stray):
            trial = list(result)
            for i in marked:
                trial[i] = _with_value(symbols[i], True)
            for i in plain:
                trial[i] = _with_value(symbols[i], False)
            after = _length(tr._split_into_measures(trial)[m], staves)
            options.append((abs(after - typical), len(plain), after, trial))
        options.sort(key=lambda o: o[:2])
        _, _, after, trial = options[0]
        # A printed "3" is strong evidence, but a bar that already had its length keeps it, and
        # a mark that takes the bar further from its usual length is not a triplet's (OCR reads
        # a fermata as "3", and short bars before a fermata pickup are common in hymns)
        if trial == result or (before == typical and after != typical) or abs(after - typical) > abs(before - typical):
            continue
        result = trial
        changed += 1
    return result, changed
