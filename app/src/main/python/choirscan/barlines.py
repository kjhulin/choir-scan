"""Barlines homr missed.

When the transformer misses a barline, two bars come out as one bar twice as long in every
part. The app then numbers every later bar one too low, the practice range ends in the
wrong place, and the rhythm repair keeps the long bar as "the score is written that way".

A bar of one staff (both staves of a grand staff) that lasts exactly two or more times as
long as the usual bar is split where the usual bar would end, if a chord starts exactly
there and no note is still sounding across it.
"""

from __future__ import annotations

from fractions import Fraction

from homr import triplet_restoration as tr
from homr.transformer.vocabulary import EncodedSymbol


def _ends(measure: tr.Measure) -> list[tuple[Fraction, Fraction, list[int]]]:
    """(start, latest end so far, note indices) for every chord, in playing order."""
    out = []
    latest = Fraction(0)
    for (start, notes), chord in zip(tr._play(measure), measure):
        latest = max([latest] + [end for _, end in notes])
        out.append((start, latest, [index for _, _, index in chord]))
    return out


def split_long_bars(symbols: list[EncodedSymbol]) -> tuple[list[EncodedSymbol], int]:
    """Returns the symbols with a barline added inside every doubled bar, and how many."""
    measures = tr._split_into_measures(symbols)
    lengths = [max((end for _, notes in tr._play(m) for _, end in notes), default=Fraction(0)) for m in measures]
    known = sorted(x for x in lengths if x > 0)
    if len(known) < 3:
        return symbols, 0
    typical = known[len(known) // 2]
    # Only when most bars have the usual length: otherwise "usual" means nothing
    if sum(1 for x in known if x == typical) * 2 < len(known):
        return symbols, 0
    cuts: list[int] = []
    for measure, length in zip(measures, lengths):
        k = length / typical
        if k.denominator != 1 or k < 2:
            continue
        chords = _ends(measure)
        found = []
        for i, (start, _, indices) in enumerate(chords):
            if i == 0 or start % typical != 0:
                continue
            before = [x for c in chords[:i] for x in c[2]]
            after = [x for c in chords[i:] for x in c[2]]
            # Nothing sounds across the cut, and the tokens are in that order too
            if chords[i - 1][1] <= start and max(before) < min(after):
                found.append(min(indices))
        if len(found) == k - 1:
            cuts.extend(found)
    if not cuts:
        return symbols, 0
    out: list[EncodedSymbol] = []
    at = set(cuts)
    for i, s in enumerate(symbols):
        if i in at:
            out.append(EncodedSymbol("barline"))
        out.append(s)
    return out, len(cuts)
