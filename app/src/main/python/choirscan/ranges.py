"""Checks each sung staff's notes against the voice it was labelled with.

After reading, a staff labelled Soprano whose notes sit low in the treble clef, or one
labelled Bass whose notes sit high in the bass clef, is likely mislabelled: the result is
a suggestion for the user, never a silent change (labels can be right and the music
unusual). Written pitches are used, before the tenor's treble-8 clef moves notes down an
octave, so an alto or tenor line in treble clef can't be told apart: only S versus A/T
(treble) and T versus B (bass) are checked.
"""
from __future__ import annotations

import statistics
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any

_STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
MIN_NOTES = 8

# Only clear cases (a label must not be flagged for an unusual but right part: second
# sopranos sit low, tenors written in treble clef sit as high as sopranos):
# a voice on a clef it isn't written in, a median far outside the voice, or two staves of
# one system whose labels go against their notes (the "Soprano" staff below the "Alto").
_S_TOO_LOW = 60  # treble clef, median at or below C4
_A_TOO_HIGH = 76  # treble clef, median at or above E5
_T_TOO_LOW = 47  # bass clef, median at or below B2
_B_TOO_HIGH = 62  # bass clef, median at or above D4
_CROSSED = 5  # semitones by which the higher voice's median sits under the lower one's
_RANK = {"S": 0, "A": 1, "T": 2, "Br": 3, "B": 4}


@dataclass
class Suggestion:
    system: int  # index among the systems found (as in the staff map)
    line: int  # 5-line staff within the system
    label: list[str]
    suggest: list[str]
    median: int  # median written MIDI pitch

    def as_json(self) -> dict[str, Any]:
        return {"system": self.system, "line": self.line, "label": self.label, "suggest": self.suggest, "median": self.median}


def _slot_notes(part: ET.Element) -> list[list[tuple[int, str]]]:
    """Per measure of a homr part: (written MIDI pitch, clef sign) of each note."""
    out: list[list[tuple[int, str]]] = []
    sign = "G"
    for measure in part.findall("measure"):
        notes: list[tuple[int, str]] = []
        for el in measure:
            if el.tag == "attributes":
                c = el.find("clef/sign")
                if c is not None and c.text:
                    sign = c.text
            elif el.tag == "note":
                p = el.find("pitch")
                if p is None:
                    continue
                step, octave = p.findtext("step"), p.findtext("octave")
                if step not in _STEPS or not (octave or "").lstrip("-").isdigit():
                    continue
                alter = int(float(p.findtext("alter") or 0))
                notes.append(((int(octave) + 1) * 12 + _STEPS[step] + alter, sign))
        out.append(notes)
    return out


def _voice(code: str) -> str:
    return code.rstrip("123abc")


def suggest_for(label: list[str], pitches: list[int], sign: str) -> list[str] | None:
    """A better label for one staff with these notes, or None when the label may fit."""
    if len(label) != 1 or len(pitches) < MIN_NOTES:
        return None
    voice, num = _voice(label[0]), label[0][len(_voice(label[0])):]
    median = statistics.median(pitches)
    if sign == "G":
        if voice in ("B", "Br"):
            return ["T" + num]  # the low voice written in treble clef: the tenors' octave-treble
        if voice == "S" and median <= _S_TOO_LOW:
            return ["A" + num]
        if voice == "A" and median >= _A_TOO_HIGH:
            return ["S" + num]
    elif sign == "F":
        if voice in ("S", "A"):
            return [("T" if median >= 55 else "B") + num]
        if voice == "T" and median <= _T_TOO_LOW:
            return ["B" + num]
        if voice == "B" and median >= _B_TOO_HIGH:
            return ["T" + num]
    return None


def crossed(staves: list[tuple[int, list[str], float, str]]) -> dict[int, list[str]]:
    """Within one system: (line, label, median, clef) of each checked staff. Two staves on
    the same clef whose labels put the higher voice on the lower notes swap labels."""
    out: dict[int, list[str]] = {}
    for a in staves:
        for b in staves:
            la, lb = _voice(a[1][0]), _voice(b[1][0])
            if a[0] in out or b[0] in out or a[3] != b[3] or a[3] not in ("G", "F") or la == lb:
                continue
            if la not in _RANK or lb not in _RANK or (a[3] == "G" and "T" in (la, lb)):
                continue  # tenors written in treble clef sound an octave below their notes
            na, nb = a[1][0][len(la):], b[1][0][len(lb):]
            if na and nb and na != nb:
                continue  # divided parts (S2 and A1) often cross
            if _RANK[la] < _RANK[lb] and a[2] + _CROSSED <= b[2]:
                out[a[0]], out[b[0]] = list(b[1]), list(a[1])
    return out


def check(rec: Any) -> list[Suggestion]:
    """Suggestions for staves whose notes don't fit their label (see the module doc)."""
    parts = rec.xml.findall("part")
    notes = [_slot_notes(p) for p in parts]
    by_system: dict[int, list[tuple[int, list[str], float, str]]] = {}
    medians: dict[tuple[int, int], int] = {}
    out: list[Suggestion] = []
    for b in rec.staffs:
        if b.staves != 1 or b.slot < 0 or b.slot >= len(notes) or b.system >= len(rec.spans):
            continue
        span = rec.spans[b.system].get(b.slot)
        lines = rec.slot_lines[b.slot] if b.slot < len(rec.slot_lines) else []
        if span is None or len(lines) != 1 or len(lines[0]) != 1:
            continue
        got = [n for m in notes[b.slot][span.first:span.first + span.count] for n in m]
        signs = {s for _, s in got}
        if len(signs) != 1 or len(got) < MIN_NOTES:
            continue  # a clef change inside the system, or too few notes to tell
        sign = signs.pop()
        pitches = [p for p, _ in got]
        system = rec.live[b.system] if b.system < len(rec.live) else b.system
        median = statistics.median(pitches)
        medians[(system, b.layout_index)] = int(median)
        better = suggest_for(list(lines[0]), pitches, sign)
        if better:
            out.append(Suggestion(system, b.layout_index, list(lines[0]), better, int(median)))
        else:
            by_system.setdefault(system, []).append((b.layout_index, list(lines[0]), median, sign))
    for system, staves in by_system.items():
        for line, better in crossed(staves).items():
            label = next(x[1] for x in staves if x[0] == line)
            out.append(Suggestion(system, line, label, better, medians[(system, line)]))
    return sorted(out, key=lambda x: (x.system, x.line))
