"""One key signature for each stretch of music between key changes.

Every line of music repeats the key signature, and homr reads it again at the start of each
system. It sometimes reads one sharp or flat too few there (Bach "bwv110.7": two sharps on the
first line, one on the others), and then writes every note of that line by the wrong key: each
C# came out as C. Nothing about such a bar looks wrong (it adds up, it's in tune with itself),
so the app never asked about it.

A real key change is printed after a double barline, or in the middle of a line. So here, per
part, the music is cut into stretches at those places only, each stretch gets one key (the
one with more sharps or flats when lines disagree: homr drops them, it rarely adds one), and the notes of bars read in another key are written by the stretch's
key: a note that took its sharp or flat from the wrong key signature gets the right one. A
natural sign homr read (alter 0 written out) is kept.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import Counter

STEPS = "CDEFGAB"
DOUBLE = {"light-light", "light-heavy", "heavy-light", "heavy-heavy"}


def key_alters(fifths: int) -> dict[str, int]:
    out = dict.fromkeys(STEPS, 0)
    for s in "FCGDAEB"[: max(0, fifths)]:
        out[s] = 1
    for s in "BEADGCF"[: max(0, -fifths)]:
        out[s] = -1
    return out


def _double_before(measures: list[ET.Element], i: int) -> bool:
    here = [b for b in measures[i].findall("barline") if b.get("location") == "left"]
    there = [b for b in measures[i - 1].findall("barline") if b.get("location", "right") == "right"] if i else []
    return any(b.findtext("bar-style") in DOUBLE for b in here + there)


def _respell(measure: ET.Element, wrong: int, right: int) -> int:
    was, now = key_alters(wrong), key_alters(right)
    changed = 0
    for note in measure.iter("note"):
        p = note.find("pitch")
        if p is None:
            continue
        step = p.findtext("step")
        if was.get(step) == now.get(step):
            continue
        a = p.find("alter")
        alter = int(round(float(a.text))) if a is not None and a.text else 0
        if alter != was[step] or (a is not None and alter == 0):
            continue  # its own accidental, or a natural sign homr read
        if now[step]:
            if a is None:
                a = ET.Element("alter")
                p.insert(list(p).index(p.find("step")) + 1, a)
            a.text = str(now[step])
        elif a is not None:
            p.remove(a)
        changed += 1
    return changed


def _choose(read: list[int]) -> int:
    """The key of a stretch from the keys its bars were read in. homr loses a sharp or flat
    from a key signature far more often than it adds one, so of the keys read on a fair share
    of the bars (a quarter), the one with the most sharps or flats wins; between sharps and
    flats, the most bars."""
    votes = Counter(read)
    common = [f for f, n in votes.items() if n * 4 >= len(read)] or list(votes)
    sharps = sum(votes[f] for f in common if f > 0)
    flats = sum(votes[f] for f in common if f < 0)
    side = [f for f in common if (f > 0) == (sharps >= flats) or f == 0]
    return max(side, key=lambda f: (abs(f), votes[f]))


def steady(score: ET.Element) -> int:
    """Fixes key signatures misread at the start of a line of music, in homr's score
    (see the module docstring). Returns the number of notes respelled."""
    changed = 0
    for part in score.findall("part"):
        measures = part.findall("measure")
        if not measures:
            continue
        read: list[int] = []
        cuts = [0]
        key = 0
        for i, m in enumerate(measures):
            k = m.find("attributes/key/fifths")
            if k is not None and (k.text or "").lstrip("-").isdigit():
                new = int(k.text)
                line_start = m.find("print[@new-system='yes']") is not None
                if i and new != key and (not line_start or _double_before(measures, i)):
                    cuts.append(i)  # a printed key change
                key = new
            read.append(key)
        cuts.append(len(measures))
        for a, b in zip(cuts, cuts[1:]):
            if b <= a:
                continue
            best = _choose(read[a:b])
            for i in range(a, b):
                k = measures[i].find("attributes/key/fifths")
                if k is not None:
                    k.text = str(best)
                if read[i] != best:
                    changed += _respell(measures[i], read[i], best)
    return changed
