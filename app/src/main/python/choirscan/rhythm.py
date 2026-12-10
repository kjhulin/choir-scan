"""Repairs bars whose rhythm doesn't add up, using the other parts as context.

homr sometimes misses an augmentation dot, reads a dot that isn't there, or invents a rest.
One wrong line then makes its bar too short or too long, and since every part's bar is as
long as its longest line, the whole choir gets a stray pause in that bar.

First, a staff with two voices (a piano right hand with stems up and stems down, the lower
voice with its own rests) is re-timed voice by voice: homr's shared timeline can put one
voice's notes after the other's, so the bar reads too long although each voice adds up.
Each voice (homr's slot: upper or upper2) is laid out note after note from the start of the
bar, which is how a player counts it, and kept where that fills the bar better.

For every bar we compare each line (one layer of one staff) with the time signature:
- If some lines fill the bar exactly, they are the context: a short or over-full line is
  fixed with the fewest edits (add or remove a dot, remove a rest, insert a missing rest)
  that make it fill the bar with its notes starting where the complete lines have notes.
  When the result lines up completely, the fix is trusted.
- If no line fills the bar, we make a best guess, preferring notes on the beat, and mark
  the bar as unsure so the app asks the user to check it. When several staves agree on the
  same odd length, the best guess is that the score is written that way (or has its own
  mistake): the bar is kept and only marked, except a first or last bar (pickups), which
  is left alone.
"""

from __future__ import annotations

import itertools
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

from choirscan.voices import SourceNote, SourcePart, SourceStaff, merged_attributes  # noqa: F401

UNSURE_CONFIDENCE = 0.5  # below the app's "unsure" threshold (candidates.UNSURE = 0.8)


@dataclass
class RhythmFixes:
    # (slot, part-local bar, old onset in whole notes) -> new onset, for every moved note
    shifts: dict[tuple[int, int, Fraction], Fraction] = field(default_factory=dict)
    # (slot, part-local bar) whose rhythm was guessed: the user should check it
    unsure: set[tuple[int, int]] = field(default_factory=set)
    # Single notes to check after a guessed repair: (slot, bar, staff, onset in whole notes)
    unsure_notes: set[tuple[int, int, int, Fraction]] = field(default_factory=set)
    fixed: int = 0  # lines repaired from context

    def apply_to(self, anchors: list[Any]) -> None:
        """Moves note anchors (positions on the image) with their notes, and marks guessed bars."""
        for a in anchors:
            new = self.shifts.get((a.part, a.measure, a.onset))
            if new is not None:
                a.onset = new
            staff = 2 if str(a.position).startswith("lower") else 1
            if (a.part, a.measure) in self.unsure or (a.part, a.measure, staff, a.onset) in self.unsure_notes:
                a.confidence = min(a.confidence, UNSURE_CONFIDENCE)

    def summary(self) -> str | None:
        parts = []
        if self.fixed:
            parts.append(f"fixed the rhythm of {self.fixed} line{'s' if self.fixed != 1 else ''} from the other parts")
        if self.unsure or self.unsure_notes:
            n = len(self.unsure | {(k, m) for k, m, _, _ in self.unsure_notes})
            parts.append(f"guessed the rhythm in {n} bar{'s' if n != 1 else ''} (marked for checking)")
        return ("Rhythm: " + "; ".join(parts) + ".") if parts else None


@dataclass
class _Event:
    onset: int  # divisions from the start of the bar
    dur: int
    notes: list[SourceNote]

    @property
    def is_rest(self) -> bool:
        return all(n.midi is None for n in self.notes)

    @property
    def dotted(self) -> bool:
        return self.notes[0].element.find("dot") is not None

    @property
    def typed(self) -> bool:
        return self.notes[0].element.find("type") is not None

    @property
    def tuplet(self) -> bool:
        return self.notes[0].element.find("time-modification") is not None


@dataclass
class _Line:
    slot: int
    measure: int
    divisions: int
    events: list[_Event]
    staff: SourceStaff

    @property
    def end(self) -> int:
        return max((e.onset + e.dur for e in self.events), default=0)


# An edit: (kind, event index, change in divisions). Kinds: "dot", "undot", "drop" (a rest),
# "gap" (insert a rest of the change before the event), "halve" / "double" (a note read as the
# wrong kind: a filled quarter notehead taken for a hollow half on a photo, or the other way).
Edit = tuple[str, int, int]

NOTE_TYPES = ["32nd", "16th", "eighth", "quarter", "half", "whole"]
RETYPE = {"halve": -1, "double": 1}


def _nominal(part: SourcePart) -> list[int]:
    """Bar length in divisions from the time signature in force, per bar of a part."""
    out = []
    beats, beat_type = 4, 4
    for m, measure in enumerate(part.measures):
        attrs = merged_attributes(measure)
        if attrs is not None and attrs.find("time") is not None:
            t = attrs.find("time")
            try:
                beats = int(t.findtext("beats", "4"))
                beat_type = int(t.findtext("beat-type", "4"))
            except ValueError:
                pass
        out.append(int(Fraction(beats * 4, beat_type) * part.divisions_by_measure[m]))
    return out


def _lines(part_index: int, staff: SourceStaff, measure: int, divisions: int) -> list[_Line]:
    by_layer: dict[str, list[SourceNote]] = {}
    for n in staff.notes:
        if n.measure == measure and not n.is_grace:
            by_layer.setdefault(n.layer, []).append(n)
    lines = []
    for notes in by_layer.values():
        events: list[_Event] = []
        for n in sorted(notes, key=lambda n: n.onset):
            if events and events[-1].onset == n.onset:
                events[-1].notes.append(n)
                events[-1].dur = max(events[-1].dur, n.duration)
            else:
                events.append(_Event(n.onset, n.duration, [n]))
        # Only sequential lines can be repaired by shifting
        if any(a.onset + a.dur > b.onset for a, b in zip(events, events[1:])):
            continue
        if events:
            lines.append(_Line(part_index, measure, divisions, events, staff))
    return lines


def _voice_layer(staff: int, position: str) -> str:
    """The MusicXML voice of a homr slot, as homr numbers voices (4 per staff)."""
    return str((staff - 1) * 4 + (2 if position.endswith("2") else 1))


def repack(staff: SourceStaff, measure: int, target: int) -> int:
    """Re-times an over-full bar of a staff voice by voice (see the module notes).
    Returns how many voices were moved."""
    notes = [n for n in staff.notes if n.measure == measure]
    timed = [n for n in notes if not n.is_grace]
    if not timed or max(n.onset + n.duration for n in timed) <= target:
        return 0
    if any(not n.position for n in notes):
        return 0  # not read by homr with its slots: nothing to go on
    by_slot: dict[str, list[SourceNote]] = {}
    for n in timed:
        by_slot.setdefault(n.position, []).append(n)
    plans: dict[str, list[tuple[SourceNote, int]]] = {}
    for slot, ns in by_slot.items():
        events: list[list[SourceNote]] = []
        for n in sorted(ns, key=lambda n: n.onset):  # stable: same onset keeps the written order
            if events and events[-1][0].onset == n.onset:
                events[-1].append(n)
            else:
                events.append([n])
        if any(len({n.duration for n in e}) > 1 for e in events):
            return 0  # notes of different lengths on one stem: leave the bar to the repair below
        t = 0
        plan = []
        for e in events:
            plan.extend((n, t) for n in e)
            t += e[0].duration
        now = max(n.onset + n.duration for n in ns)
        # An over-full voice with gaps: the gaps are homr's timeline, not the music. Laid out
        # note after note it may still be short (a misread note), which the repair below handles.
        if t == target or abs(t - target) < abs(now - target) or now > target >= t:
            plans[slot] = plan
    if not plans:
        return 0
    for slot, plan in plans.items():
        # A grace note goes with the note it leads into
        graces = [n for n in notes if n.is_grace and n.position == slot]
        lead = {id(g): min((n for n, _ in plan if n.onset >= g.onset), key=lambda n: n.onset, default=None) for g in graces}
        for n, onset in plan:
            n.onset = onset
        for g in graces:
            if lead[id(g)] is not None:
                g.onset = lead[id(g)].onset
    # One layer per slot, so the voices are counted apart from here on
    for n in notes:
        n.layer = _voice_layer(staff.staff, n.position)
        voice = n.element.find("voice")
        if voice is not None:
            voice.text = n.layer
    return len(plans)


def _candidates(line: _Line, delta: int) -> list[list[Edit]]:
    singles: list[Edit] = []
    for i, e in enumerate(line.events):
        # A triplet's length comes from its "3": the repair never dots or undots one
        if e.typed and e.dotted and not e.tuplet and e.dur % 3 == 0:
            singles.append(("undot", i, -(e.dur // 3)))
        if e.typed and not e.dotted and not e.tuplet and e.dur % 2 == 0:
            singles.append(("dot", i, e.dur // 2))
        if e.is_rest:
            singles.append(("drop", i, -e.dur))
        elif e.typed and not e.dotted and not e.tuplet:
            kinds = {n.element.findtext("type") for n in e.notes}
            if len(kinds) == 1 and (kind := kinds.pop()) in NOTE_TYPES:
                if kind != NOTE_TYPES[0] and e.dur % 2 == 0:
                    singles.append(("halve", i, -(e.dur // 2)))
                if kind != NOTE_TYPES[-1]:
                    singles.append(("double", i, e.dur))
    out: list[list[Edit]] = []
    if delta > 0:
        # A missing rest somewhere (at the end it's the plain padding the bar would get anyway)
        for i in range(len(line.events) + 1):
            out.append([("gap", i, delta)])
    for k in (1, 2):
        for combo in itertools.combinations(singles, k):
            if len({i for _, i, _ in combo}) < k:
                continue
            if k > 1 and any(kind in RETYPE for kind, _, _ in combo):
                continue  # a note of the wrong kind only on its own: with another edit it fits too much
            if sum(c for _, _, c in combo) == delta:
                out.append(list(combo))
    # Over-full by several invented rests
    rests = [s for s in singles if s[0] == "drop"]
    if delta < 0:
        for combo in itertools.combinations(rests, 3):
            if sum(c for _, _, c in combo) == delta:
                out.append(list(combo))
    return out


def _new_onsets(line: _Line, edits: list[Edit]) -> list[tuple[_Event, int, int]] | None:
    """(event, new onset, new duration) for the kept events after the edits."""
    by_index = {i: (kind, c) for kind, i, c in edits}
    shift = 0
    out = []
    for i, e in enumerate(line.events):
        kind, c = by_index.get(i, (None, 0))
        if kind == "gap":
            shift += c
        onset = e.onset + shift
        if kind == "drop":
            shift -= e.dur
            continue
        dur = e.dur
        if kind in ("dot", "undot", "halve", "double"):
            dur += c
            shift += c
        out.append((e, onset, dur))
    return out


def _score(result: list[tuple[_Event, int, int]], refs: list[set[int]] | None, beat: int, edits: list[Edit]) -> tuple:
    """Lower is better: how far the line is from the closest complete line (or from the beat),
    then fewer edits, then fewer notes moved and a dot before an inserted rest."""
    onsets = {o for e, o, _ in result if not e.is_rest}
    if refs:
        miss = min(len(onsets ^ r) for r in refs)
    else:
        half = beat // 2 or 1
        miss = sum(1 for o in onsets if o % half != 0)
    moved = sum(1 for e, o, _ in result if not e.is_rest and o != e.onset)
    gaps = sum(1 for k, _, _ in edits if k == "gap")
    # A note read as the wrong kind is rarer than a dot or rest misread: only when nothing else fits as well
    retyped = sum(1 for k, _, _ in edits if k in RETYPE)
    if refs:
        # Notes that already line up with the other parts should stay put
        return (miss, len(edits), retyped, moved, gaps)
    # Alone, a misread dot is likelier than a rest missing from a sung line
    return (miss, len(edits), retyped, gaps, moved)


def _suspects(line: _Line, result: list[tuple[_Event, int, int]], edits: list[Edit]) -> set[int]:
    """New onsets of the notes a guessed repair touched or moved."""
    new = {id(e): o for e, o, _ in result}
    touched: set[int] = set()
    n = len(line.events)
    for kind, i, _ in edits:
        if kind == "drop":
            near = [j for j in (i + 1, i - 1) if 0 <= j < n]
        else:
            near = [min(i, n - 1)]
        touched.update(near)
    out = set()
    for j, e in enumerate(line.events):
        if e.is_rest or id(e) not in new:
            continue
        if j in touched or new[id(e)] != e.onset:
            out.add(new[id(e)])
    return out


def _shape(result: list[tuple[_Event, int, int]]) -> list[tuple[int, int, bool]]:
    return [(o, d, e.is_rest) for e, o, d in result]


def _apply(line: _Line, result: list[tuple[_Event, int, int]], edits: list[Edit], fixes: RhythmFixes) -> None:
    kept = {id(e) for e, _, _ in result}
    for e in line.events:
        if id(e) not in kept:
            for n in e.notes:
                if n in line.staff.notes:
                    line.staff.notes.remove(n)
    unit = line.divisions * 4
    dotted = {i: kind for kind, i, _ in edits if kind in ("dot", "undot", "halve", "double")}
    for i, (e, onset, dur) in enumerate(result):
        index = line.events.index(e)
        if onset != e.onset and not e.is_rest:
            fixes.shifts.setdefault((line.slot, line.measure, Fraction(e.onset, unit)), Fraction(onset, unit))
        for n in e.notes:
            n.onset = onset
            if index in dotted:
                n.duration = dur
                el = n.element
                d = el.find("duration")
                if d is not None:
                    d.text = str(dur)
                if dotted[index] in RETYPE:
                    t = el.find("type")
                    t.text = NOTE_TYPES[NOTE_TYPES.index(t.text) + RETYPE[dotted[index]]]
                elif dotted[index] == "dot":
                    t = el.find("type")
                    pos = list(el).index(t) + 1 if t is not None else len(el)
                    el.insert(pos, ET.Element("dot"))
                else:
                    for dot in el.findall("dot")[:1]:
                        el.remove(dot)
        e.onset = onset
        e.dur = dur


def repair(
    parts: list[SourcePart], staves: list[SourceStaff], spans: list[dict[int, Any]], starts: list[int]
) -> RhythmFixes:
    fixes = RhythmFixes()
    nominal = [_nominal(p) for p in parts]
    staves_of: dict[int, list[SourceStaff]] = {}
    for st in staves:
        staves_of.setdefault(st.part, []).append(st)
    bars: dict[int, list[_Line]] = {}
    for s, sp in enumerate(spans):
        for k, x in sp.items():
            if k >= len(parts):
                continue
            for j in range(x.count):
                m = x.first + j
                if m >= len(parts[k].measures):
                    continue
                div = parts[k].divisions_by_measure[m]
                for st in staves_of.get(k, []):
                    fixes.fixed += repack(st, m, nominal[k][m])
                    bars.setdefault(starts[s] + j, []).extend(_lines(k, st, m, div))
    last = max(bars, default=0)

    def agreed(g: int) -> Fraction | None:
        """The bar length every line of bar g has, if they all agree."""
        ls = {Fraction(line.end, line.divisions * 4) for line in bars.get(g, [])}
        return ls.pop() if len(ls) == 1 else None

    for g, lines in sorted(bars.items()):
        if not lines:
            continue
        unit0 = lines[0].divisions * 4
        target_w = Fraction(nominal[lines[0].slot][lines[0].measure], unit0)  # whole notes

        def length(line: _Line) -> Fraction:
            return Fraction(line.end, line.divisions * 4)

        if all(length(line) == target_w for line in lines):
            continue
        complete = [line for line in lines if length(line) == target_w]
        if not complete and len({length(line) for line in lines}) == 1:
            if g in (0, last):
                continue  # a pickup or a short last bar, the same in every part
            here = agreed(g)
            if any(
                (o := agreed(g + d)) is not None and here + o == target_w for d in (-1, 1)
            ):
                continue  # one bar split in two (at a line break, a repeat or a fermata)
            if len({(line.slot, line.staff.staff) for line in lines}) > 1:
                # Separate staves read the same odd length: likely how the score is written
                # (or its own mistake). Keep it, but ask the user to check.
                fixes.unsure.update((line.slot, line.measure) for line in lines)
                continue
        # The note onsets of each complete line: a wrong line should match one of them
        refs_w = [{Fraction(e.onset, c.divisions * 4) for e in c.events if not e.is_rest} for c in complete]
        for line in lines:
            if length(line) == target_w:
                continue
            unit = line.divisions * 4
            target = int(target_w * unit)
            delta = target - line.end
            refs = [{int(o * unit) for o in r if (o * unit).denominator == 1} for r in refs_w]
            beat = unit // 4
            scored = []
            for edits in _candidates(line, delta):
                result = _new_onsets(line, edits)
                if result is None:
                    continue
                sc = _score(result, refs, beat, edits)
                # A note of the wrong kind only where it makes the line start its notes exactly where
                # another part does (a dot misread is likelier: Bach bwv11.6 bar 6 on a photo)
                if sc[0] and any(kind in RETYPE for kind, _, _ in edits):
                    continue
                scored.append((sc, edits, result))
            if not scored:
                fixes.unsure.add((line.slot, line.measure))
                continue
            scored.sort(key=lambda x: x[0])
            sc, edits, result = scored[0]
            suspects = _suspects(line, result, edits)
            _apply(line, result, edits, fixes)
            # Trusted only for one edit, better than any other repair, after which the line's notes
            # start exactly where another part's do (or, for an accompaniment, where some part's
            # notes start). Padding the end is never trusted: something is missing.
            runner_up = next((x[0] for x in scored[1:] if _shape(x[2]) != _shape(result)), None)
            onsets = {o for e, o, _ in result if not e.is_rest}
            fits = bool(refs) and (sc[0] == 0 or onsets <= set().union(*refs))
            padded = edits[0][0] == "gap" and edits[0][1] == len(line.events)
            if fits and len(edits) == 1 and not padded and (runner_up is None or sc < runner_up):
                fixes.fixed += 1
            else:
                # Point at the notes to check: those that moved and the one where it went wrong
                for o in suspects:
                    fixes.unsure_notes.add((line.slot, line.measure, line.staff.staff, Fraction(o, unit)))
    return fixes
