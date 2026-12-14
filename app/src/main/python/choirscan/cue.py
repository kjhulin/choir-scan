"""Small (cue) notes printed for one verse's rhythm.

Hymnals print a later verse's rhythm with small notes where its syllables don't fit the
normal notes: two small quarters beside a half note for "ho-ly", say. homr can't tell note
sizes apart, so it reads them as ordinary notes and the bar runs long.

Here the noteheads homr's segmentation found are measured: a notehead well under the
staff's normal size is small. In a bar with small notes, those notes (plus a note right
next to them whose head merged with a normal one, when the bar is still too long without
it) are taken out of the bar's timeline, if what's left then fills the bar exactly. They
become grace notes for the rest of the pipeline (no time, no part splits, no rhythm
repair) and keep where they sit in the bar and how long they are in two attributes.

The lyrics step gives each group of cue notes the verse whose syllables sit under them
(more syllables there than normal notes to carry them). At the end, finish() writes the
cue notes as a second MusicXML voice of their bar with <cue/>, as printed: the player
sings them only for their verse.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import Counter
from fractions import Fraction
from typing import Any

ONSET = "choirscan-cue-onset"  # where the cue note starts in its bar, whole notes ("1/4")
LENGTH = "choirscan-cue-length"  # how long it is, whole notes

# A notehead is small below this share of a normal one's area (width x height in staff
# spaces). Printed cue heads are 60-75% of normal size; normal heads measure 1.1-1.6.
SMALL_AREA = 0.9
# How far (staff spaces) a symbol's position may be from the notehead it's matched with.
# homr's positions come from the model's attention and are rough.
MATCH_X = 1.2
MATCH_Y = 2.0


def _heads(staff: Any, to_input: Any) -> list[tuple[float, float, float]]:
    """(x, y, area in square staff spaces) of every notehead on a staff, in input image pixels."""
    unit = float(staff.average_unit_size) or 1.0
    out = []
    for n in staff.get_notes():
        w, h = (float(v) for v in n.box.size)
        x, y = to_input((float(n.center[0]), float(n.center[1])))
        out.append((float(x), float(y), w * h / unit / unit))
    return out


def _is_small(sym: Any, heads: list[tuple[float, float, float]], unit: float) -> bool:
    c = getattr(sym, "image_coordinates", None)
    if c is None:
        return False
    near = [h for h in heads if abs(h[0] - c[0]) <= MATCH_X * unit and abs(h[1] - c[1]) <= MATCH_Y * unit]
    if not near:
        return False
    best = min(near, key=lambda h: abs(h[0] - c[0]) * 2 + abs(h[1] - c[1]))
    return best[2] < SMALL_AREA


def _grace(rhythm: str) -> str | None:
    """note_4. -> note_4G. (the vocabulary's grace form); None if it has none (tuplets)."""
    kind, kern = rhythm.split("_", 1)
    digits = kern.rstrip(".")
    if not digits.isdigit() or int(digits) not in (1, 2, 4, 8, 16, 32) or "G" in kern:
        return None
    return f"{kind}_{digits}G{kern[len(digits):]}"


def mark(symbols: list[Any], staff: Any, to_input: Any) -> int:
    """Finds the cue notes of one staff (homr's symbols for it) and turns them into grace
    notes that remember their place. Returns how many notes were marked."""
    from homr import music_xml_generator as mxg  # noqa: PLC0415

    from choirscan import multirest  # noqa: PLC0415

    unit = float(staff.average_unit_size) or 1.0
    heads = _heads(staff, to_input)
    if not any(h[2] < SMALL_AREA for h in heads):
        return 0

    # Each note and rest with its bar, onset and length, as homr's MusicXML will time them
    groups = mxg.split_mixed_chords(mxg.add_tuplet_start_stop(mxg.group_into_chords(symbols)))
    bars: list[list[tuple[Any, Fraction, Fraction, Any]]] = [[]]
    clock = mxg.GroupClock()
    for g in groups:
        r = g.symbols[0].rhythm
        if r == "newline" or "barline" in r or "repeat" in r:
            if bars[-1]:
                bars.append([])
                clock = mxg.GroupClock()
            continue
        if not r.startswith(("note", "rest")):
            continue
        if len(g.symbols) == 1 and multirest.rest_bars(r) > 1:
            continue
        try:
            clock.wait_for_voices(g)
            t = clock.time
            for x in g.symbols:
                if x.rhythm.startswith(("note", "rest")) and "G" not in x.rhythm:
                    bars[-1].append((x, t, x.get_duration().fraction, g))
            clock.advance(g)
        except Exception:  # noqa: BLE001
            continue
    lengths = [max((t + d for _, t, d, _ in b), default=Fraction(0)) for b in bars if b]
    if not lengths:
        return 0
    nominal = Counter(lengths).most_common(1)[0][0]
    if nominal <= 0:
        return 0

    marked = 0
    for bar in bars:
        notes = [e for e in bar if e[0].rhythm.startswith("note")]
        small = {id(e[0]) for e in notes if _is_small(e[0], heads, unit)}
        # A chord is all small or not cue at all
        for e in notes:
            if id(e[0]) in small and any(x.rhythm.startswith("note") and id(x) not in small for x in e[3].symbols):
                small.discard(id(e[0]))
        if not small:
            continue
        cue = set(small)

        def normal_end() -> Fraction:
            return max((t + d for x, t, d, _ in bar if id(x) not in cue), default=Fraction(0))

        # A cue note on top of a normal one: their heads merge and measure normal size
        order = [e[0] for e in bar]
        while normal_end() > nominal:
            over = normal_end() - nominal
            nxt = None
            for i, x in enumerate(order):
                if id(x) in cue or not x.rhythm.startswith("note"):
                    continue
                beside = (i > 0 and id(order[i - 1]) in cue) or (i + 1 < len(order) and id(order[i + 1]) in cue)
                d = next(dd for xx, _, dd, _ in bar if xx is x)
                if beside and d == over:
                    nxt = x
                    break
            if nxt is None:
                break
            cue.add(id(nxt))
        # Notes printed small whose heads merged with a normal one (same pitch, same place),
        # found by where they are in their voice's line: right before or after the cue notes
        dur = {id(x): d for x, _, d, _ in bar}
        for layer in {getattr(e[0], "position", "") for e in bar if id(e[0]) in cue}:
            line = [e for e in bar if getattr(e[0], "position", "") == layer]
            others = [e for e in bar if getattr(e[0], "position", "") != layer and id(e[0]) not in cue]
            changed = True
            while changed:
                changed = False
                pos = [i for i, e in enumerate(line) if id(e[0]) in cue]
                for i in (pos[0] - 1, pos[-1] + 1):
                    if not 0 <= i < len(line) or id(line[i][0]) in cue or not line[i][0].rhythm.startswith("note"):
                        continue
                    x, _, d, g = line[i]
                    # In a chord with a longer note: the long one is the normal note
                    short = [
                        y for y in g.symbols
                        if id(y) in dur and id(y) not in cue and any(dur.get(id(z), 0) > dur[id(y)] for z in g.symbols)
                    ]
                    if short:
                        cue.update(id(y) for y in short)
                        changed = True
                        break
                    # Alone in a second voice beside a voice that fills the bar
                    partial = bool(others) and max(t + dd for _, t, dd, _ in others) == nominal and sum(
                        (e[2] for e in line if id(e[0]) not in cue), Fraction(0)
                    ) < nominal
                    if partial:
                        cue.add(id(x))
                        changed = True
                        break
        cue_notes = [e for e in bar if id(e[0]) in cue]
        total = sum((d for _, _, d, _ in cue_notes), Fraction(0))
        normal = [e for e in bar if id(e[0]) not in cue]
        def fills(entries: list) -> bool:
            """Each voice of these notes runs through the bar, note after note, without gaps."""
            longest: dict[tuple[str, int], Fraction] = {}  # a chord counts once, as its longest note
            for x, _, d, g in entries:
                key = (getattr(x, "position", ""), id(g))
                longest[key] = max(longest.get(key, Fraction(0)), d)
            sums: dict[str, Fraction] = {}
            for (layer, _), d in longest.items():
                sums[layer] = sums.get(layer, Fraction(0)) + d
            return bool(sums) and all(v == nominal for v in sums.values())

        # The bar didn't add up with them, and does without them
        if fills(bar) or not fills(normal) or total > nominal or total == 0:
            _debug("reject", bar, cue, nominal)
            continue
        _debug("accept", bar, cue, nominal)
        if any(_grace(x.rhythm) is None for x, _, _, _ in cue_notes):
            continue
        # The cue notes start with the normal note they're printed beside
        first = cue_notes[0][0]
        fx = first.image_coordinates[0] if first.image_coordinates else None
        start = Fraction(0)
        placed = [e for e in normal if e[0].image_coordinates is not None]
        if fx is not None and placed:
            start = min(placed, key=lambda e: abs(e[0].image_coordinates[0] - fx))[1]
        start = min(start, nominal - total)
        t = start
        for x, _, d, _ in cue_notes:
            x.rhythm = _grace(x.rhythm)
            x._duration = None
            x.cue_onset = t
            x.cue_length = d
            t += d
            marked += 1
            _out_of_chord(symbols, x)
    return marked


def _out_of_chord(symbols: list[Any], x: Any) -> None:
    """Takes a cue note out of a chord it was read into with a normal note (homr would drop
    a grace note inside a chord); it goes right after the chord."""
    i = next((k for k, s in enumerate(symbols) if s is x), None)
    if i is None:
        return
    before = i > 0 and symbols[i - 1].rhythm == "chord"
    after = i + 1 < len(symbols) and symbols[i + 1].rhythm == "chord"
    if not before and not after:
        return
    # The chord's last symbol
    end = i
    while end + 2 < len(symbols) and symbols[end + 1].rhythm == "chord":
        end += 2
    del symbols[i]
    del symbols[i - 1 if before else i]
    end -= 2
    symbols.insert(end + 1, x)


def _debug(what: str, bar: list, cue: set, nominal: Fraction) -> None:
    import os  # noqa: PLC0415

    if os.environ.get("CHOIRSCAN_CUE_DEBUG"):
        print("cue", what, nominal, [(x.rhythm, x.position, str(t), id(x) in cue) for x, t, _, _ in bar])


def is_cue(note: ET.Element) -> bool:
    return note.get(ONSET) is not None or note.find("cue") is not None


def cue_onset(note: ET.Element) -> Fraction | None:
    v = note.get(ONSET)
    return Fraction(v) if v is not None else None


def finish(score: ET.Element) -> int:
    """Writes each bar's cue notes (graces that remember their place) as a second voice of
    the bar, with <cue/> and their real lengths. Returns how many were written."""
    from choirscan.voices import merged_attributes  # noqa: PLC0415

    written = 0
    for part in score.findall("part"):
        divisions = 1
        measures = part.findall("measure")
        for m_index, m in enumerate(measures):
            a = merged_attributes(m)
            if a is not None and a.findtext("divisions"):
                divisions = int(a.findtext("divisions"))
            cues = [n for n in m.findall("note") if n.get(ONSET) is not None]
            if not cues:
                continue
            for n in cues:
                m.remove(n)
            # The bar's length: its first voice, note after note
            bar_len = 0
            for el in m:
                if el.tag == "note" and el.find("chord") is None and el.find("grace") is None:
                    bar_len += int(el.findtext("duration", "0"))
                elif el.tag == "forward":
                    bar_len += int(el.findtext("duration", "0"))
            spans = [(Fraction(n.get(ONSET)), Fraction(n.get(LENGTH)), n) for n in cues]
            # Finer divisions where a cue note needs them (an eighth in a bar of quarters)
            need = 1
            for on, ln, _ in spans:
                for v in (on, ln):
                    q = v * 4 * divisions
                    need = max(need, q.denominator)
            if need > 1:
                _rescale(m, need, divisions, measures[m_index + 1] if m_index + 1 < len(measures) else None)
                divisions *= need
                bar_len *= need
            end = max(int((on + ln) * 4 * divisions) for on, ln, _ in spans)
            if bar_len <= 0 or end > bar_len:
                continue
            closing = [b for b in m.findall("barline") if b.get("location") != "left"]
            for b in closing:
                m.remove(b)
            m.append(_move("backup", bar_len))
            t = 0
            for on, ln, n in sorted(spans, key=lambda s: s[0]):
                start, dur = int(on * 4 * divisions), int(ln * 4 * divisions)
                if start < t:
                    continue
                if start > t:
                    m.append(_move("forward", start - t, voice=True))
                m.append(_cue_note(n, dur))
                t = start + dur
                written += 1
            if t < bar_len:
                m.append(_move("forward", bar_len - t, voice=True))
            for b in closing:
                m.append(b)
    return written


def _move(tag: str, duration: int, voice: bool = False) -> ET.Element:
    el = ET.Element(tag)
    ET.SubElement(el, "duration").text = str(duration)
    if voice:
        ET.SubElement(el, "voice").text = "2"
    return el


def _cue_note(n: ET.Element, duration: int) -> ET.Element:
    """A grace note that remembers its place, as a MusicXML cue note of voice 2."""
    out = ET.Element("note")
    out.append(ET.Element("cue"))
    for child in n:
        if child.tag in ("grace", "chord", "duration", "cue"):
            continue
        if child.tag == "voice":
            child.text = "2"
        if child.tag == "type":
            child.set("size", "cue")
        out.append(child)
    # MusicXML order: cue, pitch or rest, duration, then the rest
    at = 1
    for k, c in enumerate(list(out)):
        if c.tag in ("pitch", "rest", "unpitched"):
            at = k + 1
    d = ET.Element("duration")
    d.text = str(duration)
    out.insert(at, d)
    if out.find("voice") is None:
        v = ET.Element("voice")
        v.text = "2"
        out.insert(at + 1, v)
    return out


def _rescale(m: ET.Element, factor: int, divisions: int, following: ET.Element | None) -> None:
    """Multiplies a bar's divisions by factor (and its durations with it); the next bar goes back."""
    for el in m.iter("duration"):
        el.text = str(int(el.text or "0") * factor)
    attrs = m.find("attributes")
    if attrs is None:
        attrs = ET.Element("attributes")
        m.insert(0, attrs)
    d = attrs.find("divisions")
    if d is None:
        d = ET.Element("divisions")
        attrs.insert(0, d)
    d.text = str(divisions * factor)
    if following is not None:
        fa = following.find("attributes")
        if fa is None:
            fa = ET.Element("attributes")
            following.insert(0, fa)
        if fa.find("divisions") is None:
            fd = ET.Element("divisions")
            fd.text = str(divisions)
            fa.insert(0, fd)
