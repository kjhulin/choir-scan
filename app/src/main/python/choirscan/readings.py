"""Whole-bar readings for the "Check bars" choices, built from the other voices.

homr's own second guesses (candidates._options) change one note at a time. Most wrong bars
on choral scores need a change that no single note's guess holds:

- A note two voices share (one notehead with two stems, common in hymns) is given to one
  voice only; the other gets a rest or a gap there. Reading: take that note from the voice
  that has it.
- Notes read too short (quarters as eighths in the lower voice of a shared staff), leaving
  gaps. Reading: hold each note until the next one starts.
- A key-signature sharp or flat lost from some line of music on (every C# read as C).
  Reading: the notes as the key signature says.
- A voice whose rhythm went wrong while another voice with the same number of notes moves
  the same way (hymns are mostly homophonic). Reading: that voice's rhythm, own pitches.

Each reading is scored by how well it agrees with the music around it, as a singer reading
the page would check it: does the bar add up, do its notes start where the other voices'
notes start, does it follow the key the other voices follow.
"""

from __future__ import annotations

import copy
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

STEPS = "CDEFGAB"
SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
TYPES = [(Fraction(4), "whole", 0), (Fraction(3), "half", 1), (Fraction(2), "half", 0), (Fraction(3, 2), "quarter", 1),
         (Fraction(1), "quarter", 0), (Fraction(3, 4), "eighth", 1), (Fraction(1, 2), "eighth", 0),
         (Fraction(3, 8), "16th", 1), (Fraction(1, 4), "16th", 0), (Fraction(1, 8), "32nd", 0)]
TYPE_OF = {d: (t, dots) for d, t, dots in TYPES}
# How far (semitones) a note another voice holds may be from this voice's own notes to be shared
SHARE_RANGE = 9


def key_alters(fifths: int) -> dict[str, int]:
    sharps, flats = "FCGDAEB", "BEADGCF"
    out = dict.fromkeys(STEPS, 0)
    for s in sharps[: max(0, fifths)]:
        out[s] = 1
    for s in flats[: max(0, -fifths)]:
        out[s] = -1
    return out


@dataclass
class Event:
    onset: Fraction  # quarters from the start of the bar
    length: Fraction  # quarters
    notes: list[ET.Element]  # main note then chord followers; empty for a rest

    @property
    def sounding(self) -> bool:
        return bool(self.notes) and self.notes[0].find("rest") is None


@dataclass
class Bar:
    el: ET.Element
    divisions: int
    fifths: int
    target: Fraction  # quarters the bar should hold
    events: list[Event] = field(default_factory=list)
    simple: bool = True

    @property
    def length(self) -> Fraction:
        return max((e.onset + e.length for e in self.events), default=Fraction(0))

    def sounding(self) -> list[Event]:
        return [e for e in self.events if e.sounding]


def parse_bar(measure: ET.Element, divisions: int, fifths: int, target: Fraction) -> Bar:
    bar = Bar(measure, divisions, fifths, target)
    t = 0
    for el in measure:
        if el.tag in ("backup", "forward"):
            bar.simple = False
            t += int(el.findtext("duration", "0")) * (-1 if el.tag == "backup" else 1)
        elif el.tag == "note":
            if el.find("grace") is not None or el.find("cue") is not None:
                continue
            if el.find("chord") is not None:
                if bar.events:
                    bar.events[-1].notes.append(el)
                continue
            d = int(el.findtext("duration", "0"))
            notes = [el] if el.find("rest") is None else []
            bar.events.append(Event(Fraction(t, divisions), Fraction(d, divisions), notes))
            t += d
    return bar


def midi(note: ET.Element) -> int | None:
    p = note.find("pitch")
    if p is None:
        return None
    alter = int(round(float(p.findtext("alter", "0") or 0)))
    return 12 * (int(p.findtext("octave", "4")) + 1) + SEMITONES[p.findtext("step", "C")] + alter


# ------------------------------------------------------------------ writing a bar


def _set_length(note: ET.Element, length: Fraction, divisions: int) -> bool:
    if length not in TYPE_OF or (length * divisions).denominator != 1:
        return False
    kind, dots = TYPE_OF[length]
    note.find("duration").text = str(int(length * divisions))
    t = note.find("type")
    if t is None:
        t = ET.Element("type")
        note.insert(list(note).index(note.find("duration")) + 1, t)
    t.text = kind
    for d in note.findall("dot"):
        note.remove(d)
    at = list(note).index(t) + 1
    for i in range(dots):
        note.insert(at + i, ET.Element("dot"))
    tm = note.find("time-modification")
    if tm is not None:
        note.remove(tm)
    return True


def _rests(length: Fraction, divisions: int) -> list[ET.Element] | None:
    out = []
    while length > 0:
        piece = next((d for d, _, dots in TYPES if d <= length and dots == 0), None)
        if piece is None or (piece * divisions).denominator != 1:
            return None
        r = ET.Element("note")
        ET.SubElement(r, "rest")
        ET.SubElement(r, "duration").text = str(int(piece * divisions))
        ET.SubElement(r, "voice").text = "1"
        _set_length(r, piece, divisions)
        out.append(r)
        length -= piece
    return out


def write_bar(bar: Bar, events: list[Event]) -> ET.Element | None:
    """The bar with its notes replaced by `events` (sounding ones; rests fill the gaps)."""
    m = copy.deepcopy(bar.el)
    first = next((i for i, el in enumerate(m) if el.tag == "note"), len(m))
    for el in [el for el in m if el.tag == "note"]:
        m.remove(el)
    out: list[ET.Element] = []
    t = Fraction(0)
    for e in sorted(events, key=lambda e: e.onset):
        if e.onset < t:
            return None  # overlapping notes in one voice
        if e.onset > t:
            gap = _rests(e.onset - t, bar.divisions)
            if gap is None:
                return None
            out += gap
        for k, n in enumerate(e.notes):
            n = copy.deepcopy(n)
            if not _set_length(n, e.length, bar.divisions):
                return None
            if k == 0 and n.find("chord") is not None:
                n.remove(n.find("chord"))
            out.append(n)
        t = e.onset + e.length
    if t < bar.target:
        tail = _rests(bar.target - t, bar.divisions)
        if tail is None:
            return None
        out += tail
    for i, n in enumerate(out):
        m.insert(first + i, n)
    return m


# ------------------------------------------------------------------ scoring


def onset_agreement(own: list[Event], others: list[list[Event]]) -> float:
    """How well this voice's note starts match where the other voices' notes start (0-1)."""
    mine = {e.onset for e in own}
    if not mine or not others:
        return 0.0
    counts = Counter(e.onset for o in others for e in o)
    common = {t for t, c in counts.items() if c >= max(1, (len(others) + 1) // 2)}
    hit = len(mine & set(counts)) / len(mine)
    covered = len(common & mine) / len(common) if common else 1.0
    return (hit + covered) / 2


def score(bar: Bar, events: list[Event], others: list[list[Event]], key_ok: float, changes: int) -> float:
    end = max((e.onset + e.length for e in events), default=Fraction(0))
    # The voice's notes should fill the bar: too long is wrong, short means a missing note or rest
    fills = 1.0 if end == bar.target else (0.5 if end < bar.target else 0.0)
    # A sung line seldom stops for a rest in the middle of a bar while the others sing on
    ordered = sorted(events, key=lambda e: e.onset)
    gaps = sum(1 for a, b in zip(ordered, ordered[1:]) if b.onset > a.onset + a.length)
    # Time the voice sings: a bar of a sung part is seldom mostly silent while the others sing
    sung = sum((e.length for e in events), Fraction(0))
    others_sung = [sum((e.length for e in o), Fraction(0)) for o in others]
    busy = float(min(1, sung / max(others_sung))) if others_sung and max(others_sung) > 0 else 1.0
    return fills + onset_agreement(events, others) + busy + key_ok - 0.3 * gaps - 0.15 * changes


# ------------------------------------------------------------------ readings


def _clone(note: ET.Element) -> ET.Element:
    n = copy.deepcopy(note)
    for tag in ("lyric", "tie", "chord", "time-modification", "stem", "beam"):
        for el in n.findall(tag):
            n.remove(el)
    nots = n.find("notations")
    if nots is not None:
        for el in list(nots):
            if el.tag in ("tied", "slur", "tuplet"):
                nots.remove(el)
    n.attrib.pop("homr-position", None)
    n.attrib.pop("homr-conf", None)
    return n


def _shared_fill_events(bar: Bar, own: list[Event], others: list[list[Event]]) -> tuple[list[Event], int]:
    """Notes another voice starts where this voice has nothing: taken over (one notehead, two stems)."""
    pitches = [m for e in own for m in [midi(e.notes[0])] if m is not None]
    events = list(own)
    added = 0
    starts = {e.onset for e in own}
    for donor in others:
        for d in donor:
            if d.onset in starts or d.onset >= bar.target:
                continue
            covered = any(e.onset < d.onset < e.onset + e.length for e in events)
            if covered:
                continue
            m = midi(d.notes[0])
            if m is None or not pitches or min(abs(m - p) for p in pitches) > SHARE_RANGE:
                continue
            nxt = min([e.onset for e in events if e.onset > d.onset] + [bar.target])
            events.append(Event(d.onset, min(d.length, nxt - d.onset), [_clone(d.notes[0])]))
            starts.add(d.onset)
            added += 1
    return sorted(events, key=lambda e: e.onset), added


def _stretch(bar: Bar, events: list[Event]) -> tuple[list[Event], int]:
    """Each note held until the next starts (the last until the bar ends)."""
    out, changed = [], 0
    events = sorted(events, key=lambda e: e.onset)
    for i, e in enumerate(events):
        nxt = events[i + 1].onset if i + 1 < len(events) else bar.target
        if nxt > e.onset + e.length and nxt - e.onset in TYPE_OF:
            out.append(Event(e.onset, nxt - e.onset, e.notes))
            changed += 1
        else:
            out.append(e)
    return out, changed


def _close(bar: Bar, events: list[Event]) -> tuple[list[Event], int]:
    """Rests inside the voice's line taken out: the notes after move earlier (homr put a note
    too late, or invented a rest)."""
    out, t, moved = [], Fraction(0), 0
    for e in sorted(events, key=lambda e: e.onset):
        if e.onset != t:
            moved += 1
        out.append(Event(t, e.length, e.notes))
        t += e.length
    return out, moved


def _pushes(bar: Bar, events: list[Event], donors: list[list[Event]]) -> list[list[Event]]:
    """A note the voice on the same staff shares, put back where this voice's line lost it: the
    voice's later notes move on to make room (its bar was short by that much). One reading per
    note that fits."""
    events = sorted(events, key=lambda e: e.onset)
    short = bar.target - (events[-1].onset + events[-1].length) if events else Fraction(0)
    pitches = [m for e in events for m in [midi(e.notes[0])] if m is not None]
    out = []
    for donor in donors:
        for d in donor:
            length = min(d.length, short)
            if length <= 0 or length not in TYPE_OF or d.onset >= bar.target:
                continue
            at = next((k for k, e in enumerate(events) if e.onset == d.onset), None)
            m = midi(d.notes[0])
            if at is None or m is None or not pitches or min(abs(m - p) for p in pitches) > SHARE_RANGE:
                continue
            if midi(events[at].notes[0]) == m:
                continue
            moved = [Event(e.onset + length, e.length, e.notes) for e in events[at:]]
            out.append(events[:at] + [Event(d.onset, length, [_clone(d.notes[0])])] + moved)
    return out


def _respell(bar: Bar, events: list[Event], fifths: int) -> tuple[list[Event], int]:
    """Notes as the key signature says (no written accidentals: homr keeps none)."""
    key = key_alters(fifths)
    out, changed = [], 0
    for e in events:
        notes = []
        for n in e.notes:
            p = n.find("pitch")
            if p is None:
                notes.append(n)
                continue
            step = p.findtext("step", "C")
            alter = int(round(float(p.findtext("alter", "0") or 0)))
            if alter != key[step]:
                n = copy.deepcopy(n)
                p = n.find("pitch")
                a = p.find("alter")
                if key[step]:
                    if a is None:
                        a = ET.Element("alter")
                        p.insert(1, a)
                    a.text = str(key[step])
                elif a is not None:
                    p.remove(a)
                changed += 1
            notes.append(n)
        out.append(Event(e.onset, e.length, notes))
    return out, changed


def _merge_rhythm(own: list[Event], donor: list[Event]) -> list[Event] | None:
    """This voice's notes laid on the donor's rhythm, the donor's pitch in the slots left over;
    which slots are left over is chosen so the line moves as smoothly as it can (singers' lines
    move mostly by step)."""
    from itertools import combinations  # noqa: PLC0415

    own_p = [midi(e.notes[0]) for e in own]
    don_p = [midi(e.notes[0]) for e in donor]
    if None in own_p or None in don_p:
        return None
    best = None
    for spare in combinations(range(len(donor)), len(donor) - len(own)):
        line, it = [], iter(own_p)
        for k in range(len(donor)):
            line.append(don_p[k] if k in spare else next(it))
        if any(abs(don_p[k] - own_p[min(len(own_p) - 1, max(0, k - 1))]) > SHARE_RANGE for k in spare):
            continue
        cost = sum(abs(a - b) for a, b in zip(line, line[1:]))
        if best is None or cost < best[0]:
            best = (cost, spare)
    if best is None:
        return None
    out, it = [], iter(own)
    for k, d in enumerate(donor):
        out.append(Event(d.onset, d.length, [_clone(d.notes[0])] if k in best[1] else next(it).notes))
    return out


def _key_votes(others_bars: list[Bar], fifths: int) -> dict[str, int]:
    """Per step, how many other voices' notes in this bar follow the key minus those that don't."""
    key = key_alters(fifths)
    votes: Counter = Counter()
    for b in others_bars:
        for e in b.sounding():
            p = e.notes[0].find("pitch")
            step = p.findtext("step", "C")
            alter = int(round(float(p.findtext("alter", "0") or 0)))
            if key[step]:
                votes[step] += 1 if alter == key[step] else -1
    return votes


def _key_ok(events: list[Event], fifths: int, votes: dict[str, int]) -> float:
    """0 when this voice breaks the key where the other voices keep it, else 0.5."""
    key = key_alters(fifths)
    for e in events:
        p = e.notes[0].find("pitch") if e.notes else None
        if p is None:
            continue
        step = p.findtext("step", "C")
        alter = int(round(float(p.findtext("alter", "0") or 0)))
        if key[step] and alter != key[step] and votes.get(step, 0) > 0:
            return 0.0
    return 0.5


def readings(
    bar: Bar, others_bars: list[Bar], fifths: int, partners: list[Bar] | None = None
) -> tuple[float, list[tuple[float, str, ET.Element]]]:
    """The as-read score, and other readings [(score, label, measure)] best first. partners:
    the voices that share this voice's staff (only they can share its noteheads)."""
    partners = partners or []
    if not bar.simple:
        return 0.0, []
    others = [b.sounding() for b in others_bars if b.sounding()]
    votes = _key_votes(others_bars, fifths)
    own = bar.sounding()
    base = score(bar, own, others, _key_ok(own, fifths, votes), 0)
    out: list[tuple[float, str, ET.Element]] = []

    def add(events: list[Event], changes: int, label: str) -> None:
        if not changes:
            return
        m = write_bar(bar, events)
        if m is not None:
            out.append((score(bar, events, others, _key_ok(events, fifths, votes), changes), label, m))

    donors = [b.sounding() for b in partners if b.sounding()] or others
    tried: set = set()
    for steps in (("fill",), ("fill", "stretch"), ("stretch",), ("close",), ("close", "fill"),
                  ("close", "fill", "stretch"), ("close", "stretch")):
        events, changes, labels = own, 0, []
        for step in steps:
            if step == "fill":
                events, n = _shared_fill_events(bar, events, donors)
                label = "the note it shares with the other voice on its staff"
            elif step == "stretch":
                events, n = _stretch(bar, events)
                label = "notes held to the next note"
            else:
                events, n = _close(bar, events)
                label = "rests inside the line taken out"
            if n:
                changes += 1  # each kind of change counts once: a singer fixes a bar in one idea
                labels.append(label)
        key = tuple((e.onset, e.length, id(e.notes[0]) if e.notes else None) for e in events)
        if changes and key not in tried:
            tried.add(key)
            add(events, changes, "; ".join(labels))
    for pushed in _pushes(bar, own, donors):
        add(pushed, 1, "the note it shares with the other voice on its staff, later notes moved on")
        held, n = _stretch(bar, pushed)
        if n:
            add(held, 2, "the note it shares with the other voice on its staff, later notes moved on and held")
    spelled, n_key = _respell(bar, own, fifths)
    add(spelled, n_key, "as the key signature says")
    # Another voice's rhythm with this voice's own pitches; where that voice has a note or two
    # more, the shared ones (one notehead, two stems) are taken from it
    for o in others:
        if len(o) == len(own) and [e.onset for e in o] != [e.onset for e in own]:
            events = [Event(d.onset, d.length, e.notes) for d, e in zip(o, own)]
            add(events, sum(1 for d, e in zip(o, own) if (d.onset, d.length) != (e.onset, e.length)),
                "the rhythm the other voices sing")
        elif 0 < len(o) - len(own) <= 2 and own:
            events = _merge_rhythm(own, o)
            if events is not None:
                add(events, len(o) - len(own) + sum(1 for e in events if e.notes and e.notes[0] in
                                                   [x.notes[0] for x in own] and not any(
                                                       x.notes[0] is e.notes[0] and (x.onset, x.length) == (e.onset, e.length)
                                                       for x in own)),
                    "with the note it shares with another voice, in that voice's rhythm")
    out.sort(key=lambda r: -r[0])
    return base, out


def bar_context(score_el: ET.Element) -> tuple[list[list[Bar]], int]:
    """Every part's bars, and the key (fifths) most parts start in."""
    from choirscan.voices import merged_attributes  # noqa: PLC0415

    parts: list[list[Bar]] = []
    starts: Counter = Counter()
    targets: dict[int, Fraction] = {}
    for part in score_el.findall("part"):
        bars = []
        divisions, fifths, beats = 1, 0, Fraction(4)
        first = None
        for i, m in enumerate(part.findall("measure")):
            a = merged_attributes(m)
            if a is not None:
                if a.findtext("divisions"):
                    divisions = int(a.findtext("divisions"))
                if a.findtext("key/fifths"):
                    fifths = int(a.findtext("key/fifths"))
                    first = fifths if first is None else first
                if (a.findtext("time/beats") or "").isdigit() and (a.findtext("time/beat-type") or "").isdigit():
                    beats = Fraction(4 * int(a.findtext("time/beats")), int(a.findtext("time/beat-type")))
            targets.setdefault(i, beats)
            bars.append(parse_bar(m, divisions, fifths, targets[i]))
        if first is not None:
            starts[first] += 1
        parts.append(bars)
    # A pickup or the last bar may be short: when every voice agrees, that is its length
    n = max((len(b) for b in parts), default=0)
    for i in (0, n - 1):
        here = [b[i] for b in parts if 0 <= i < len(b) and b[i].sounding()]
        lengths = {b.length for b in here}
        if len(lengths) == 1:
            short = lengths.pop()
            for b in parts:
                if 0 <= i < len(b) and short < b[i].target:
                    b[i].target = short
    return parts, (starts.most_common(1)[0][0] if starts else 0)
