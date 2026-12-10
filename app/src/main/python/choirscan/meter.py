"""Time signatures that agree across the parts.

Where homr.number_recognition read both printed numbers of a time signature (a small model
that reads the digits on the image, <time read="yes">), they are used as printed. Otherwise
the top number is taken from the bars, as below.

homr's transformer reads only the bottom number of a time signature ("timeSignature/8") and guesses the top
number from the median bar length up to the next one it keeps. In music whose meter changes
often (Chilcott's "Shepherd's Carol": 6/8, 3/4, 2/4, 9/8, 7/8, 3/8 ...) that goes wrong, and
staves that show no time signature (a part that enters later, a hidden staff) keep the old one.

Here, per bar of the whole score (systems laid end to end): a printed time signature in any
staff starts a new meter. Its bottom number is the one most staves read there, and its length
is the most common length of the bars up to the next change, over every staff that has notes
in them. Every part then gets the same time signatures, and bars that are only a whole-bar
rest get that length.

A bottom number of 8 is also checked against the rhythm: on a photocopy a printed "4" can read as
"8" (Parkinson's "Ave Maria", 3/4 read as 6/8). A 6/8 or 12/8 stretch whose notes start on
quarter beats (eighth 2 or 4 of a dotted-quarter group) rather than on dotted-quarter beats is
3/4 or 6/4.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import Counter
from fractions import Fraction
from typing import Any

ATTR_ORDER = {"divisions": 0, "key": 1, "time": 2, "staves": 3, "part-symbol": 4, "instruments": 5, "clef": 6}


def _onsets(measure: ET.Element, divisions: int) -> list[Fraction]:
    """Where each note or rest (not a chord tone or grace note) starts, in quarters from the bar's start."""
    t = 0
    out = []
    for el in measure:
        if el.tag == "note":
            if el.find("grace") is not None or el.find("chord") is not None:
                continue
            out.append(Fraction(t, divisions or 1))
            t += int(el.findtext("duration", "0") or 0)
        elif el.tag == "backup":
            t -= int(el.findtext("duration", "0") or 0)
        elif el.tag == "forward":
            t += int(el.findtext("duration", "0") or 0)
    return out


def _simple_not_compound(onsets: list[Fraction]) -> bool:
    """True when notes start on quarter beats inside dotted-quarter groups (eighth 2 or 4 of 6)
    clearly more than on the middle dotted-quarter beat (eighth 3): the bar counts in quarters."""
    simple = compound = 0
    for o in onsets:
        e = o * 2
        if e.denominator != 1:
            continue
        r = int(e) % 6
        if r in (2, 4):
            simple += 1
        elif r == 3:
            compound += 1
    return simple >= 2 and simple > 2 * compound


def _measure_length(measure: ET.Element, divisions: int) -> tuple[Fraction, bool]:
    """(length in quarters, whether the bar has a pitched note).

    A voice that is only one rest is a whole-bar rest: it looks the same in every meter, so its
    length is homr's guess from the old meter. When another voice has notes, it doesn't count
    (Shepherd's Carol: a 2/4 bar whose piano left hand rests was read as 3/4)."""
    t = 0
    pitched = False
    last_dur = 0
    voices: dict[tuple[str, str], dict[str, Any]] = {}
    other_end = 0
    for el in measure:
        if el.tag == "note":
            d = int(el.findtext("duration", "0") or 0)
            if el.find("grace") is not None:
                continue
            v = voices.setdefault((el.findtext("staff", "1"), el.findtext("voice", "1")),
                                  dict(end=0, notes=0, rests=0))
            is_pitched = el.find("pitch") is not None or el.find("unpitched") is not None
            v["notes" if is_pitched else "rests"] += 1
            if el.find("chord") is not None:
                v["end"] = max(v["end"], t - last_dur + d)
                continue
            pitched = pitched or is_pitched
            t += d
            last_dur = d
            v["end"] = max(v["end"], t)
        elif el.tag == "backup":
            t -= int(el.findtext("duration", "0") or 0)
        elif el.tag == "forward":
            t += int(el.findtext("duration", "0") or 0)
            other_end = max(other_end, t)
    lone_rest = [v for v in voices.values() if v["notes"] == 0 and v["rests"] == 1]
    kept = [v for v in voices.values() if v not in lone_rest]
    if pitched and kept:
        end = max([other_end] + [v["end"] for v in kept])
    else:
        end = max([other_end] + [v["end"] for v in voices.values()])
    return Fraction(end, divisions or 1), pitched


def _bars(part: ET.Element) -> list[dict[str, Any]]:
    """Per measure of a part: divisions in force, printed time (beats, beat-type) if any, length."""
    out = []
    divisions = 1
    for m in part.findall("measure"):
        time = None
        read = None
        hidden = False
        for a in m.findall("attributes"):
            if a.findtext("divisions"):
                divisions = int(a.findtext("divisions"))
            t = a.find("time")
            if t is not None and t.findtext("beat-type") and t.get("guessed") != "yes":
                time = (int(t.findtext("beats", "4")), int(t.findtext("beat-type", "4")))
                hidden = t.get("print-object") == "no"
                if t.get("read") == "yes":  # both numbers read from the image (homr.number_recognition)
                    read = time
        length, pitched = _measure_length(m, divisions)
        out.append(dict(el=m, divisions=divisions, time=time, read=read, length=length, pitched=pitched, hidden=hidden,
                        onsets=_onsets(m, divisions)))
    return out


def _meter(length: Fraction, beat_type: int) -> tuple[int, int]:
    """(beats, beat-type) for a bar of `length` quarters, keeping the printed bottom number if it fits."""
    for bt in (beat_type, 8, 16, 32):
        beats = length * bt / 4
        if beats.denominator == 1 and beats > 0:
            return int(beats), bt
    return 4, 4


def plan(parts: list[list[dict[str, Any]]], where: list[list[int | None]], n_bars: int,
         from_image: set[int] | None = None, unread: set[int] | None = None) -> list[tuple[int, int]]:
    """The meter of every bar of the score. where[k][m] is the score bar of part k's measure m.
    Bars whose meter was read as printed are added to from_image; a printed change that could
    neither be read nor measured (only rests follow) adds its first bar to unread."""
    printed: dict[int, Counter] = {}
    read: dict[int, Counter] = {}
    lengths: dict[int, Counter] = {}
    onsets: dict[int, list[Fraction]] = {}
    for k, bars in enumerate(parts):
        for m, b in enumerate(bars):
            g = where[k][m]
            if g is None:
                continue
            if b["time"] is not None:
                printed.setdefault(g, Counter())[b["time"][1]] += 1
            if b.get("read") is not None:
                read.setdefault(g, Counter())[b["read"]] += 1
            if b["pitched"] and b["length"] > 0:
                lengths.setdefault(g, Counter())[b["length"]] += 1
                onsets.setdefault(g, []).extend(b.get("onsets", []))
    changes = sorted(set(printed) | {0})
    out: list[tuple[int, int]] = []
    current = (4, 4)
    for i, c in enumerate(changes):
        stop = changes[i + 1] if i + 1 < len(changes) else n_bars
        votes: Counter = Counter()
        for g in range(c, stop):
            # A pickup (or a short last bar) doesn't set the meter, unless it's all there is
            if (g == 0 or g == n_bars - 1) and stop - c > 1:
                continue
            votes.update(lengths.get(g, Counter()))
        bt = printed[c].most_common(1)[0][0] if c in printed else current[1]
        if c in read:
            # The printed numbers, read from the image: no need to work it out. A bar that
            # doesn't fit them is a misread bar, which the app flags for checking
            current = read[c].most_common(1)[0][0]
            if from_image is not None:
                from_image.update(range(c, stop))
        elif votes:
            # The most common length; on a tie, the one the first bar has most, then the
            # longer one (homr misses notes more often than it invents them)
            top = max(votes.values())
            best = [x for x, v in votes.items() if v == top]
            first = lengths.get(c, Counter())
            length = max(best, key=lambda x: (first.get(x, 0), x))
            current = _meter(length, bt)
            if current[1] == 8 and current[0] in (6, 12):
                # only bars of the stretch's length count (a pickup's onsets are shifted)
                if _simple_not_compound([o for g in range(c, stop) if length in lengths.get(g, ())
                                         for o in onsets.get(g, [])]):
                    current = (current[0] // 2, 4)
        elif c in printed:
            current = (current[0] * bt // current[1], bt) if (current[0] * bt) % current[1] == 0 else current
            if unread is not None and c > 0:
                unread.add(c)
        out.extend([current] * (stop - c))
    return out[:n_bars]


def _set_time(measure: ET.Element, meter: tuple[int, int] | None, hidden: bool = False, read: bool = False) -> None:
    """Removes every <time> of the bar, then writes `meter` (if given) in its first <attributes>
    (not printed if hidden; marked read="yes" if read as printed, for the next pass)."""
    for a in measure.findall("attributes"):
        for t in a.findall("time"):
            a.remove(t)
    if meter is None:
        for a in measure.findall("attributes"):
            if len(a) == 0:
                measure.remove(a)
        return
    attrs = measure.find("attributes")
    if attrs is None:
        attrs = ET.Element("attributes")
        measure.insert(0, attrs)
    t = ET.SubElement(attrs, "time")
    if hidden:
        t.set("print-object", "no")
    if read:
        t.set("read", "yes")
    ET.SubElement(t, "beats").text = str(meter[0])
    ET.SubElement(t, "beat-type").text = str(meter[1])
    children = sorted(list(attrs), key=lambda e: ATTR_ORDER.get(e.tag, 9))
    for c in list(attrs):
        attrs.remove(c)
    for c in children:
        attrs.append(c)
    for a in measure.findall("attributes"):
        if len(a) == 0:
            measure.remove(a)


def _fit_rest_bar(measure: ET.Element, length: int) -> None:
    """A bar of only whole-bar rests gets the bar's length (in divisions)."""
    notes = measure.findall("note")
    if not notes or any(n.find("rest") is None for n in notes):
        return
    if not all(n.find("rest").get("measure") == "yes" for n in notes):
        return
    for el in measure:
        if el.tag in ("note", "backup"):
            d = el.find("duration")
            if d is not None:
                d.text = str(length)


def unify(score: ET.Element, spans: list[dict[int, Any]] | None = None,
          unread: set[int] | None = None) -> list[tuple[int, int]]:
    """Gives every part of homr's score the same time signatures (see the module docstring).
    spans[s][k] (first, count) says where system s's bars are in part k; without spans every
    part's measures are the score's bars. Returns the meter of every bar. unread gets the bars
    where a printed time signature could be neither read nor worked out (see plan)."""
    part_els = score.findall("part")
    parts = [_bars(p) for p in part_els]
    if spans:
        sizes = [max((x.count for x in sp.values()), default=0) for sp in spans]
        starts = [sum(sizes[:i]) for i in range(len(sizes))]
        n_bars = sum(sizes)
        where: list[list[int | None]] = [[None] * len(b) for b in parts]
        for s, sp in enumerate(spans):
            for k, x in sp.items():
                if k >= len(parts):
                    continue
                for j in range(x.count):
                    if x.first + j < len(parts[k]):
                        where[k][x.first + j] = starts[s] + j
    else:
        n_bars = max((len(b) for b in parts), default=0)
        where = [list(range(len(b))) for b in parts]
    if n_bars == 0:
        return []
    from_image: set[int] = set()
    meters = plan(parts, where, n_bars, from_image, unread)
    # Unmetered music (a chant: no time signature, no barlines across the line) comes out as
    # one long bar per line. Such a bar gets a time signature of its own length, not printed,
    # so it isn't taken for a bar with too many beats
    # (a bar given one before, on an earlier pass, keeps it)
    free: set[int] = {where[k][m] for k, bars in enumerate(parts) for m, b in enumerate(bars)
                      if b["hidden"] and where[k][m] is not None}
    if spans:
        for s, sp in enumerate(spans):
            if not sp or any(x.count != 1 for x in sp.values()):
                continue
            g = starts[s]
            read = Counter(b["length"] for k, bars in enumerate(parts) for m, b in enumerate(bars)
                           if where[k][m] == g and b["pitched"] and b["length"] > 0)
            nominal = Fraction(meters[g][0] * 4, meters[g][1])
            if read:
                length = read.most_common(1)[0][0]
                if length >= 2 * nominal:
                    meters[g] = _meter(length, 4)
                    free.add(g)
    # A pickup (or a short last bar) is as long as the parts with notes read it
    short: dict[int, Fraction] = {}
    for g in (0, n_bars - 1):
        read = Counter(b["length"] for k, bars in enumerate(parts) for m, b in enumerate(bars)
                       if where[k][m] == g and b["pitched"] and b["length"] > 0)
        if read:
            length = read.most_common(1)[0][0]
            if length < Fraction(meters[g][0] * 4, meters[g][1]):
                short[g] = length
    for k, bars in enumerate(parts):
        prev = None
        for m, b in enumerate(bars):
            g = where[k][m]
            meter = meters[g] if g is not None else prev
            if meter is None:
                meter = meters[0]
            _set_time(b["el"], meter if meter != prev or g in free else None, hidden=g in free, read=g in from_image)
            prev = meter
            length = short.get(g, Fraction(meter[0] * 4, meter[1])) if g is not None else Fraction(meter[0] * 4, meter[1])
            _fit_rest_bar(b["el"], int(length * b["divisions"]))
    return meters
