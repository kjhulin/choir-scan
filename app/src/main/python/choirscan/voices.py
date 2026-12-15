"""Turns homr's MusicXML into one part per sung voice, and trims it to a range of bars.

homr writes one part per staff (or per grand staff), with several MusicXML
voices when two singers share a staff. The player wants one simple line per
singer (Soprano, Alto, ...), so this module splits staves into voices
following the layout the user chose: shared staves are split by layer, or
by chord position (top note to the upper voice) when homr read the two
voices as chords. Keyboard staves (piano, organ) become one part per hand
with every note kept.
"""

from __future__ import annotations

import copy
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, replace
from fractions import Fraction
from typing import Any

STEP_TO_SEMITONE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}

VOICE_NAMES = {
    "S": "Soprano",
    "S1": "Soprano 1",
    "S2": "Soprano 2",
    "A": "Alto",
    "A1": "Alto 1",
    "A2": "Alto 2",
    "T": "Tenor",
    "T1": "Tenor 1",
    "T2": "Tenor 2",
    "B": "Bass",
    "B1": "Bass 1",
    "B2": "Bass 2",
    "Br": "Baritone",
}

MAX_SPLIT = 3  # sub-parts a one-voice staff can split into (Tenor 1, 2, 3)

# Keyboard staves: one part per hand (and the organ pedals), played as written with
# chords and inner voices kept, never split into singers. Value: name, General MIDI
# program (1-based), and whether it reads in bass clef by default.
KEYBOARD = {
    "PnoR": ("Piano right hand", 1, False),
    "PnoL": ("Piano left hand", 1, True),
    "OrgR": ("Organ right hand", 20, False),
    "OrgL": ("Organ left hand", 20, True),
    "Ped": ("Organ pedals", 20, True),
}


def is_keyboard(code: str) -> bool:
    return code in KEYBOARD


def voice_name(code: str) -> str:
    """Soprano for S, Soprano 3 for S3, Tenor 1b for T1b (a split of Tenor 1)."""
    if code in VOICE_NAMES:
        return VOICE_NAMES[code]
    if code in KEYBOARD:
        return KEYBOARD[code][0]
    m = re.fullmatch(r"(S|A|T|B|Br)(\d[a-c]?)", code)
    return f"{VOICE_NAMES[m.group(1)]} {m.group(2)}" if m else code


def base_voice(code: str) -> str:
    """The voice a code belongs to: T for T1 and T2b, Br for Br, Solo for Solo."""
    m = re.fullmatch(r"(Br|S|A|T|B)\d[a-c]?", code)
    return m.group(1) if m else code


def parent_code(code: str) -> str | None:
    """The code a split code came from (T for T2, T1 for T1b), else None."""
    m = re.fullmatch(r"((?:Br|S|A|T|B)\d?)([1-3a-c])", code)
    if not m or (m.group(2).isdigit() and m.group(1)[-1:].isdigit()):
        return None
    return m.group(1)


def split_codes(code: str, k: int) -> list[str]:
    """Codes for the sub-parts of a voice that splits k ways: T -> T1, T2; T1 -> T1a, T1b."""
    if k <= 1:
        return [code]
    if code[-1:].isdigit():
        return [code + "abc"[i] for i in range(k)]
    return [code + str(i + 1) for i in range(k)]

TYPES = [
    (Fraction(2), "breve"),
    (Fraction(1), "whole"),
    (Fraction(1, 2), "half"),
    (Fraction(1, 4), "quarter"),
    (Fraction(1, 8), "eighth"),
    (Fraction(1, 16), "16th"),
    (Fraction(1, 32), "32nd"),
    (Fraction(1, 64), "64th"),
]


@dataclass
class SourceNote:
    element: ET.Element
    measure: int
    onset: int  # in divisions from the start of the bar
    duration: int
    midi: int | None  # None for rests
    layer: str
    is_grace: bool
    position: str = ""  # homr's voice slot: upper, upper2 (second voice: stems down), lower, lower2
    divisions: int = 0  # divisions per quarter note in this bar (0: unknown)


@dataclass
class SourceStaff:
    part: int
    staff: int  # 1-based within the part
    notes: list[SourceNote] = field(default_factory=list)


@dataclass
class SourcePart:
    index: int
    measures: list[ET.Element]
    divisions_by_measure: list[int]
    staves: int


@dataclass
class VoiceSpec:
    code: str  # S, A, T, B, ...
    name: str
    layout_staff: int


POSITION = "homr-position"  # see pipeline._generate_xml
CONFIDENCE = "homr-conf"  # how sure homr was of a note (0-1), same
UNSURE = 0.8  # the app's threshold for asking the user to check a note (candidates.UNSURE)
CUE_ONSET = "choirscan-cue-onset"  # see choirscan.cue

ATTR_ORDER = {"divisions": 0, "key": 1, "time": 2, "staves": 3, "clef": 4}


def merged_attributes(measure: ET.Element) -> ET.Element | None:
    """homr can write several <attributes> in one bar (divisions, then clef/key/time); merge them."""
    found = measure.findall("attributes")
    if not found:
        return None
    merged = ET.Element("attributes")
    for a in found:
        for child in a:
            merged.append(child)
    return merged


def midi_of(note: ET.Element) -> int | None:
    pitch = note.find("pitch")
    if pitch is None:
        return None
    step = pitch.findtext("step", "C")
    octave = int(pitch.findtext("octave", "4"))
    alter = float(pitch.findtext("alter", "0") or 0)
    return 12 * (octave + 1) + STEP_TO_SEMITONE.get(step, 0) + int(round(alter))


def parse_layout(layout: list[list[str]]) -> list[VoiceSpec]:
    specs = []
    for i, staff in enumerate(layout):
        for code in staff:
            specs.append(VoiceSpec(code, voice_name(code), i))
    return specs


def read_parts(root: ET.Element) -> tuple[list[SourcePart], list[SourceStaff]]:
    parts: list[SourcePart] = []
    staves: list[SourceStaff] = []
    for p_index, part in enumerate(root.findall("part")):
        measures = part.findall("measure")
        divisions = 1
        n_staves = 1
        divs: list[int] = []
        by_staff: dict[int, SourceStaff] = {}
        for m_index, measure in enumerate(measures):
            attrs = merged_attributes(measure)
            if attrs is not None:
                if attrs.findtext("divisions"):
                    divisions = int(attrs.findtext("divisions"))
                if attrs.findtext("staves"):
                    n_staves = int(attrs.findtext("staves"))
            divs.append(divisions)
            t = 0
            last_onset = 0
            for child in measure:
                if child.tag == "backup":
                    t -= int(child.findtext("duration", "0"))
                elif child.tag == "forward":
                    t += int(child.findtext("duration", "0"))
                elif child.tag == "note":
                    is_chord = child.find("chord") is not None
                    is_grace = child.find("grace") is not None
                    dur = 0 if is_grace else int(child.findtext("duration", "0"))
                    onset = last_onset if is_chord else t
                    staff_no = int(child.findtext("staff", "1"))
                    layer = child.findtext("voice", "1")
                    ss = by_staff.setdefault(staff_no, SourceStaff(p_index, staff_no))
                    midi = None if child.find("rest") is not None else midi_of(child)
                    ss.notes.append(
                        SourceNote(
                            child, m_index, onset, dur, midi, layer, is_grace, child.get(POSITION, ""), divisions
                        )
                    )
                    if not is_chord:
                        last_onset = t
                        t += dur
        parts.append(SourcePart(p_index, measures, divs, n_staves))
        for s in range(1, n_staves + 1):
            staves.append(by_staff.get(s, SourceStaff(p_index, s)))
    return parts, staves


def _measure_length(part: SourcePart, m_index: int, contents: list[SourceNote]) -> int:
    end = 0
    for n in contents:
        end = max(end, n.onset + n.duration)
    if end > 0:
        return end
    # Fall back to the time signature
    beats, beat_type = 4, 4
    for i in range(m_index, -1, -1):
        attrs = merged_attributes(part.measures[i])
        if attrs is not None and attrs.find("time") is not None:
            beats = int(attrs.find("time").findtext("beats", "4"))
            beat_type = int(attrs.find("time").findtext("beat-type", "4"))
            break
    return int(Fraction(beats * 4, beat_type) * part.divisions_by_measure[m_index])


def _rest(duration: int, divisions: int, whole_measure: bool = False) -> ET.Element:
    note = ET.Element("note")
    rest = ET.SubElement(note, "rest")
    if whole_measure:
        rest.set("measure", "yes")
    ET.SubElement(note, "duration").text = str(duration)
    ET.SubElement(note, "voice").text = "1"
    if not whole_measure:
        length = Fraction(duration, divisions * 4)
        for base, name in TYPES:
            if length == base:
                ET.SubElement(note, "type").text = name
                break
            if length == base * Fraction(3, 2):
                ET.SubElement(note, "type").text = name
                ET.SubElement(note, "dot")
                break
    return note


def _clean_note(note: ET.Element, keep_chord: bool) -> ET.Element:
    n = copy.deepcopy(note)
    for tag in ("staff", "beam", "stem"):
        for e in n.findall(tag):
            n.remove(e)
    if not keep_chord:
        for e in n.findall("chord"):
            n.remove(e)
    v = n.find("voice")
    if v is None:
        v = ET.SubElement(n, "voice")
    v.text = "1"
    return n


def _attributes_for_staff(attrs: ET.Element, staff_no: int) -> ET.Element:
    a = copy.deepcopy(attrs)
    for tag in ("staves", "part-symbol"):
        for e in a.findall(tag):
            a.remove(e)
    clefs = a.findall("clef")
    keep = None
    for c in clefs:
        if c.get("number", "1") == str(staff_no):
            keep = c
    for c in clefs:
        a.remove(c)
    if keep is not None:
        keep = copy.deepcopy(keep)
        keep.attrib.pop("number", None)
        # MusicXML wants clef after key/time
        a.append(keep)
    keys = a.findall("key")
    for k in keys:
        if k.get("number") not in (None, str(staff_no)):
            a.remove(k)
        k.attrib.pop("number", None)
    children = sorted(list(a), key=lambda e: ATTR_ORDER.get(e.tag, 9))
    for c in list(a):
        a.remove(c)
    for c in children:
        a.append(c)
    return a


def _with_defaults(attrs: ET.Element | None, code: str, divisions: int) -> ET.Element:
    """Makes sure the first bar says divisions, key, time and clef, guessing what's missing."""
    a = attrs if attrs is not None else ET.Element("attributes")
    if a.find("divisions") is None:
        ET.SubElement(a, "divisions").text = str(divisions)
    if a.find("key") is None:
        ET.SubElement(ET.SubElement(a, "key"), "fifths").text = "0"
    if a.find("time") is None:
        # Marked as a guess for choirscan.meter, which rewrites every time signature
        t = ET.SubElement(a, "time", guessed="yes")
        ET.SubElement(t, "beats").text = "4"
        ET.SubElement(t, "beat-type").text = "4"
    if a.find("clef") is None:
        c = ET.SubElement(a, "clef")
        low = code[:1] in ("B",) or code == "Br" or (code in KEYBOARD and KEYBOARD[code][2])
        ET.SubElement(c, "sign").text = "F" if low else "G"
        ET.SubElement(c, "line").text = "4" if low else "2"
        if code[:1] == "T":
            ET.SubElement(c, "clef-octave-change").text = "-1"
    children = sorted(list(a), key=lambda e: ATTR_ORDER.get(e.tag, 9))
    for ch in list(a):
        a.remove(ch)
    for ch in children:
        a.append(ch)
    return a


def _choose_lines(notes: list[SourceNote], count: int, codes: list[str] | None = None) -> list[list[SourceNote]]:
    """Splits the notes of one staff into `count` lines, top voice first.

    With `codes` (the singers on the staff, top first), singers of one voice (T1, T2 over
    B) share that voice's line: the staff is split by voice first, then each voice's line
    into its singers, unison where it has one note at a time (see _split_groups).

    Decided bar by bar: homr can read two singers as two layers (stems up and down) in one
    bar and as chords in one layer in the next, e.g. where they share noteheads. Deciding
    for the whole system gave the lower singer only the bars with two layers, and rests in
    all the others."""
    def avg_pitch(ns: list[SourceNote]) -> float:
        vals = [n.midi for n in ns if n.midi is not None]
        return sum(vals) / len(vals) if vals else 0.0

    if codes is not None and len(codes) == count:
        groups = _voice_groups(codes)
        if 1 < len(groups) < count:
            return _split_groups(notes, groups)
    if count == 1:
        # One singer on this staff: the main layer; chords stay chords (divisi)
        layers: dict[str, list[SourceNote]] = {}
        for n in notes:
            layers.setdefault(n.layer, []).append(n)
        if not layers:
            return [[]]
        main = max(layers.values(), key=lambda ns: len([n for n in ns if n.midi is not None]))
        main_layer = main[0].layer
        has_main = {n.measure for n in main}
        out = []
        by_bar: dict[int, list[SourceNote]] = {}
        for n in notes:
            by_bar.setdefault(n.measure, []).append(n)
        for m in sorted(by_bar):
            bar = by_bar[m]
            if m in has_main:
                pick = main_layer
            else:
                # homr gave this bar's notes to the other layer only
                counts: dict[str, int] = {}
                for n in bar:
                    if n.midi is not None and not n.is_grace:
                        counts[n.layer] = counts.get(n.layer, 0) + 1
                pick = max(counts, key=counts.__getitem__) if counts else bar[0].layer
            # Small notes for one verse's rhythm (choirscan.cue) stay whatever layer they're in
            out += [n for n in bar if n.layer == pick or (n.is_grace and n.element.get(CUE_ONSET) is not None)]
        return [out]
    # Which layer is the upper singer: decided over the whole system, where a few notes
    # sung together don't sway it
    whole: dict[str, list[SourceNote]] = {}
    for n in notes:
        whole.setdefault(n.layer, []).append(n)
    rank = sorted(whole, key=lambda k: avg_pitch(whole[k]), reverse=True)
    lines: list[list[SourceNote]] = [[] for _ in range(count)]
    by_bar: dict[int, list[SourceNote]] = {}
    for n in notes:
        by_bar.setdefault(n.measure, []).append(n)
    for m in sorted(by_bar):
        layers = {}
        for n in by_bar[m]:
            layers.setdefault(n.layer, []).append(n)
        if len(layers) >= count:
            ordered = [layers[k] for k in sorted(layers, key=rank.index)]
            for j, ns in enumerate(ordered[:count]):
                partner = ordered[j - 1] if j else (ordered[1] if count == 2 else [])
                lines[j].extend(ns + _shared_gaps(ns, partner, lower=j > 0))
            continue
        # Fewer layers than singers: split chords by pitch within each layer
        groups: dict[tuple[int, str], list[SourceNote]] = {}
        for n in by_bar[m]:
            groups.setdefault((n.onset, n.layer), []).append(n)
        for key in sorted(groups.keys(), key=lambda k: k[0]):
            group = groups[key]
            notes_sorted = sorted(group, key=lambda n: -(n.midi if n.midi is not None else -1))
            k = len(notes_sorted)
            for j in range(count):
                idx = 0 if k == 1 else round(j * (k - 1) / (count - 1))
                lines[j].append(notes_sorted[min(idx, k - 1)])
    return lines


def _voice_groups(codes: list[str]) -> list[int]:
    """Sizes of the runs of singers of one voice, top first: [T1, T2, B] -> [2, 1]."""
    sizes: list[int] = []
    prev = None
    for c in codes:
        b = base_voice(c)
        if b == prev:
            sizes[-1] += 1
        else:
            sizes.append(1)
        prev = b
    return sizes


def _split_groups(notes: list[SourceNote], sizes: list[int]) -> list[list[SourceNote]]:
    """A staff shared by voices that divide, e.g. T1, T2 and B on one staff.

    Each voice gets its line as if it sang alone with the others (stems up to the tenors,
    down to the bass), then its singers split that line bar by bar: a chord in the tenor
    line (div.) gives Tenor 1 the top and Tenor 2 the bottom note, a single note is sung
    by both. Where homr read everything as chords on one stem and a chord has one note
    per singer, each singer takes their own note, top to bottom."""
    count = sum(sizes)
    lines: list[list[SourceNote]] = []
    for g_line, size in zip(_choose_lines(notes, len(sizes)), sizes):
        lines.extend(split_lines(g_line, size) if size > 1 else [g_line])
    by_bar: dict[int, list[SourceNote]] = {}
    for n in notes:
        by_bar.setdefault(n.measure, []).append(n)
    for m, bar in by_bar.items():
        if len({n.layer for n in bar}) >= len(sizes):
            continue
        chords: dict[tuple[int, str], list[SourceNote]] = {}
        for n in bar:
            if n.midi is not None and not n.is_grace:
                chords.setdefault((n.onset, n.layer), []).append(n)
        for (onset, _layer), chord in chords.items():
            uniq: dict[int, SourceNote] = {}
            for n in chord:
                uniq.setdefault(n.midi, n)
            if len(uniq) != count:
                continue
            ordered = [uniq[p] for p in sorted(uniq, reverse=True)]
            for j, line in enumerate(lines):
                line[:] = [n for n in line if not (n.measure == m and n.onset == onset and n.midi is not None)]
                line.append(ordered[j])
    for line in lines:
        line.sort(key=lambda n: (n.measure, n.onset, not n.is_grace))
    return lines


def split_stem_chords(st: SourceStaff, measure: int) -> int:
    """Gives each of the two singers on a staff the noteheads homr put on the other's stem.

    Where one singer is silent in the printing for a moment (a held note ended, no rest
    written because the other part's chord has both notes on one stem), homr reads a chord in
    one layer and a hole in the other: the soprano sings "G4+C4" and the alto has nothing,
    or the bass sings "G3+C3" and the tenor's bar stops a beat early. The note on the hole's
    side of the chord (lowest for the upper singer) goes to the other singer. Where the other
    singer already sings that very note then, the chord's copy of it is dropped. Also a
    note homr is unsure of that the lower singer has above the upper singer's note, at the
    same moment and length, is their shared notehead misread (Lamb of God: a shared F3 read
    as A3 for the bass). Sure crossings stay: Bach's alto goes above the soprano. Only for
    bars where the staff has exactly two layers with notes. Returns how many notes changed."""
    notes = [n for n in st.notes if n.measure == measure and not n.is_grace]
    layers: dict[str, list[SourceNote]] = {}
    for n in notes:
        layers.setdefault(n.layer, []).append(n)
    sung = {k: ns for k, ns in layers.items() if any(n.midi is not None for n in ns)}
    if len(sung) != 2:
        return 0

    def height(k: str) -> float:
        # homr's slot says it (stems down: upper2/lower2); else the line of chord tops
        pos = {n.position for n in sung[k] if n.position}
        if len(pos) == 1:
            return 0.0 if pos.pop().endswith("2") else 1000.0
        tops: dict[int, int] = {}
        for n in sung[k]:
            if n.midi is not None:
                tops[n.onset] = max(tops.get(n.onset, n.midi), n.midi)
        return sum(tops.values()) / len(tops)

    upper, lower = sorted(sung, key=height, reverse=True)
    changed = 0
    for mine, other, top in ((upper, lower, True), (lower, upper, False)):
        chords: dict[int, list[SourceNote]] = {}
        for n in layers[mine]:
            if n.midi is not None:
                chords.setdefault(n.onset, []).append(n)
        for onset, chord in sorted(chords.items()):
            if len({n.midi for n in chord}) < 2:
                continue
            # The other singer's very note: a copy on this stem
            theirs = {n.midi for n in layers[other] if n.onset == onset and n.midi is not None}
            keep = max(chord, key=lambda n: n.midi) if top else min(chord, key=lambda n: n.midi)
            for n in list(chord):
                if n is not keep and n.midi in theirs:
                    st.notes.remove(n)
                    chord.remove(n)
                    layers[mine].remove(n)
                    changed += 1
            if len({n.midi for n in chord}) < 2:
                continue
            end = onset + max(n.duration for n in chord)
            if any(o.onset < end and onset < o.onset + max(o.duration, 1) for o in layers[other]):
                continue  # the other singer has a note or a rest then: a real chord (div.)
            give = min(chord, key=lambda n: n.midi) if top else max(chord, key=lambda n: n.midi)
            ref = next(o for o in layers[other] if o.midi is not None)
            give.layer, give.position = other, ref.position
            v = give.element.find("voice")
            if v is not None:
                v.text = other
            for c in give.element.findall("chord"):
                give.element.remove(c)
            layers[mine].remove(give)
            layers[other].append(give)
            changed += 1
    # A shared notehead misread for the lower singer, above the upper singer's note
    for lo in layers[lower]:
        if lo.midi is None:
            continue
        ups = [u for u in layers[upper] if u.onset == lo.onset and u.midi is not None]
        los = [n for n in layers[lower] if n.onset == lo.onset and n.midi is not None]
        if (len(ups) == 1 and len(los) == 1 and ups[0].duration == lo.duration and lo.midi > ups[0].midi
                and float(lo.element.get(CONFIDENCE, "1")) < UNSURE):
            old = lo.element.find("pitch")
            idx = list(lo.element).index(old)
            lo.element.remove(old)
            lo.element.insert(idx, copy.deepcopy(ups[0].element.find("pitch")))
            lo.midi = ups[0].midi
            changed += 1
    return changed


# How far (semitones) a note of the other singer may be from this singer's own notes in the
# bar to be taken as a notehead they share
SHARE_RANGE = 9


def _shared_gaps(mine: list[SourceNote], theirs: list[SourceNote], lower: bool) -> list[SourceNote]:
    """Notes a singer misses where the two singers on one staff share noteheads.

    Where two singers sing the same note, the notehead has a stem up and a stem down, and
    homr often gives it to one singer only: the other gets a hole in the bar (no rest is
    printed there, so homr read none). Each hole before one of this singer's notes is filled
    with the other singer's notes that start and end exactly with it (the lowest of a chord
    for the lower singer), when they lie within reach of this singer's own notes."""
    sung = [n for n in mine if n.midi is not None and not n.is_grace]
    if not sung or not theirs:
        return []
    taken = sorted((n.onset, n.onset + n.duration) for n in mine if not n.is_grace)
    lo, hi = min(n.midi for n in sung) - SHARE_RANGE, max(n.midi for n in sung) + SHARE_RANGE
    by_onset: dict[int, SourceNote] = {}
    for u in theirs:
        if u.midi is None or u.is_grace:
            continue
        best = by_onset.get(u.onset)
        if best is None or (u.midi < (best.midi or 0) if lower else u.midi > (best.midi or 0)):
            by_onset[u.onset] = u
    fill: list[SourceNote] = []
    t = 0
    for start, end in taken + [(None, None)]:
        if start is None:
            break
        if start > t and any(n.onset == start for n in sung):
            chain, at = [], t
            while at < start and at in by_onset and lo <= by_onset[at].midi <= hi:
                chain.append(by_onset[at])
                at += by_onset[at].duration
            if at == start and chain:
                fill += [replace(u, element=copy.deepcopy(u.element), layer=sung[0].layer) for u in chain]
        t = max(t, end)
    return fill


def _streams(notes: list[SourceNote]) -> list[list[SourceNote]]:
    """The separate lines in one bar of one staff, top first.

    Each layer (stem direction) is a line; a layer with chords is several lines, split
    by pitch (top note to the upper line). A rest belongs to every line of its layer.
    """
    layers: dict[str, list[SourceNote]] = {}
    for n in notes:
        layers.setdefault(n.layer, []).append(n)
    sung = [ns for ns in layers.values() if any(n.midi is not None for n in ns)]
    if not sung:
        sung = list(layers.values())[:1]

    def avg_pitch(ns: list[SourceNote]) -> float:
        vals = [n.midi for n in ns if n.midi is not None]
        return sum(vals) / len(vals) if vals else 0.0

    out: list[list[SourceNote]] = []
    for ns in sorted(sung, key=avg_pitch, reverse=True):
        groups: dict[int, list[SourceNote]] = {}
        graces: list[SourceNote] = []
        for n in ns:
            if n.is_grace:
                graces.append(n)
            else:
                groups.setdefault(n.onset, []).append(n)
        width = max((len({n.midi for n in g}) for g in groups.values()), default=1)
        lines: list[list[SourceNote]] = [[] for _ in range(width)]
        for onset in sorted(groups):
            g = sorted(groups[onset], key=lambda n: -(n.midi if n.midi is not None else -1))
            uniq: list[SourceNote] = []  # one note per pitch
            for n in g:
                if not uniq or uniq[-1].midi != n.midi:
                    uniq.append(n)
            m = len(uniq)
            for i in range(width):
                idx = 0 if m == 1 or width == 1 else round(i * (m - 1) / (width - 1))
                lines[i].append(uniq[min(idx, m - 1)])
        lines[0][:0] = graces
        out.extend(lines)
    return out


def split_count(notes: list[SourceNote]) -> int:
    """How many ways a one-voice staff splits (1 = it doesn't).

    Counts moments where several different pitches sound on the staff, as chords or as
    two stem directions (a held note against moving ones counts too). A stray double
    notehead is ignored: a split needs at least two such moments.
    """
    starts: dict[tuple[int, int], set[int]] = {}
    for n in notes:
        if n.midi is not None and not n.is_grace:
            starts.setdefault((n.measure, n.onset), set()).add(n.midi)
    sounding = {key: set(v) for key, v in starts.items()}
    for n in notes:
        if n.midi is None or n.is_grace:
            continue
        for (m, t) in starts:
            if m == n.measure and n.onset < t < n.onset + n.duration:
                sounding[(m, t)].add(n.midi)
    # A long chord counts twice: a divided final chord (div.) is often the only one
    long: dict[tuple[int, int], bool] = {}
    for n in notes:
        if n.midi is not None and not n.is_grace:
            key = (n.measure, n.onset)
            half = n.divisions > 0 and n.duration >= 2 * n.divisions
            long[key] = long.get(key, True) and half
    best = 1
    for k in range(2, MAX_SPLIT + 1):
        if sum(2 if long.get(key) else 1 for key, v in sounding.items() if len(v) >= k) >= 2:
            best = k
    return best


def split_lines(notes: list[SourceNote], k: int) -> list[list[SourceNote]]:
    """Splits a one-voice staff into k sub-parts, bar by bar. Where the staff has a single
    line, every sub-part sings it (unison)."""
    lines: list[list[SourceNote]] = [[] for _ in range(k)]
    by_bar: dict[int, list[SourceNote]] = {}
    for n in notes:
        by_bar.setdefault(n.measure, []).append(n)
    for m in sorted(by_bar):
        streams = _streams(by_bar[m])
        s = len(streams)
        for j in range(k):
            idx = 0 if s == 1 else round(j * (s - 1) / (k - 1))
            lines[j].extend(streams[min(idx, s - 1)])
    return lines


def _lower_tenor_treble(part_el: ET.Element, code: str) -> None:
    """Tenor lines printed in treble clef sound an octave lower (the small 8 under the clef).

    homr reads that clef as a plain treble clef, which would make the tenors play an
    octave too high, so for tenor voices every plain treble clef gets
    clef-octave-change -1 and the notes under it move down an octave.
    """
    if code[:1] != "T":
        return
    lower = False
    for measure in part_el.findall("measure"):
        for el in list(measure):
            if el.tag == "attributes":
                for clef in el.findall("clef"):
                    treble = clef.findtext("sign") == "G" and clef.findtext("line", "2") == "2"
                    change = clef.find("clef-octave-change")
                    if treble and change is None:
                        ET.SubElement(clef, "clef-octave-change").text = "-1"
                        lower = True
                    else:
                        lower = False
            elif el.tag == "note" and lower:
                octave = el.find("pitch/octave")
                if octave is not None and octave.text:
                    octave.text = str(int(octave.text) - 1)


@dataclass
class Slot:
    """Where a system's bars are in one slot part of homr's MusicXML (see pipeline.Span)."""

    first: int
    count: int


@dataclass
class VoicePart:
    """One part of the per-voice score: its code (T2), the voice it came from (T), and for
    every system the slot it was read from (None where the voice doesn't appear)."""

    code: str
    base: str
    slots: list[int | None]


def _staff_state(part: SourcePart, staff_no: int) -> list[dict[str, ET.Element]]:
    """divisions, key, time and clef in force at the start of every bar of one staff."""
    out = []
    state: dict[str, ET.Element] = {}
    for m in part.measures:
        attrs = merged_attributes(m)
        if attrs is not None:
            a = _attributes_for_staff(attrs, staff_no)
            for child in a:
                state[child.tag] = child
        out.append(dict(state))
    return out


def _write_layers(measure_el: ET.Element, content: list[SourceNote], bar_len: int, divisions: int) -> None:
    """Writes a keyboard bar: each layer (stem direction) as its own MusicXML voice, chords
    kept, with <backup> between layers so they sound together."""
    layers: dict[str, list[SourceNote]] = {}
    for n in content:
        layers.setdefault(n.layer, []).append(n)
    ordered = sorted(layers.items(), key=lambda kv: kv[0])
    for number, (_layer, notes) in enumerate(ordered, start=1):
        t = 0
        last_onset = -1
        for n in notes:
            if n.is_grace:
                el = _clean_note(n.element, keep_chord=False)
            elif n.onset == last_onset:
                el = _clean_note(n.element, keep_chord=True)
                if el.find("chord") is None:
                    el.insert(0, ET.Element("chord"))
            else:
                if n.onset > t:
                    gap = _rest(n.onset - t, divisions)
                    gap.find("voice").text = str(number)
                    measure_el.append(gap)
                    t = n.onset
                elif n.onset < t:
                    continue  # overlap inside a layer: a layer must be sequential
                el = _clean_note(n.element, keep_chord=False)
                last_onset = n.onset
                t = n.onset + n.duration
            el.find("voice").text = str(number)
            measure_el.append(el)
        if bar_len and t < bar_len:
            tail = _rest(bar_len - t, divisions)
            tail.find("voice").text = str(number)
            measure_el.append(tail)
            t = bar_len
        if number < len(ordered) and t > 0:
            ET.SubElement(measure_el, "backup").append(_duration(t))


def _duration(d: int) -> ET.Element:
    e = ET.Element("duration")
    e.text = str(d)
    return e


def build_mapped(
    root: ET.Element,
    slot_lines: list[list[list[str]]],
    spans: list[dict[int, Any]],
    rhythm: Any = None,
) -> tuple[ET.Element, list[str], list[VoicePart]]:
    """One part per singer from homr's MusicXML, whose parts are slots (staff roles).

    slot_lines[k] lists the singers on each 5-line staff of slot k; spans[s][k] says which
    bars (.first, .count) system s has in slot k. A singer can be on a different staff in
    every system (alone, sharing, or absent); its bars are taken from wherever it is.
    A singer alone on a staff whose music divides gets sub-parts (Tenor 1, Tenor 2).
    With `rhythm` (a rhythm.RhythmFixes), bars that don't add up are repaired first and the
    changes recorded there, so note positions on the image can follow.
    """
    warnings: list[str] = []
    parts, staves = read_parts(root)
    staff_of = {(st.part, st.staff): st for st in staves}
    if len(parts) < len(slot_lines):
        warnings.append(f"Expected {len(slot_lines)} parts but read {len(parts)}; voices may be mixed up.")

    # Systems laid end to end: each is as long as its longest slot
    sizes = [max((x.count for x in sp.values()), default=0) for sp in spans]
    starts = [sum(sizes[:i]) for i in range(len(sizes))]
    n_measures = sum(sizes)
    # Two singers on a staff: notes homr put on the other singer's stem go back to them
    for s_i, sp in enumerate(spans):
        for k, x in sp.items():
            if k >= len(slot_lines):
                continue
            for li, line in enumerate(slot_lines[k]):
                st = staff_of.get((k, li + 1))
                if st is None or len(line) != 2 or any(is_keyboard(c) for c in line):
                    continue
                if len({base_voice(c) for c in line}) != 2:
                    continue  # one voice divided (T1, T2): its chords are its own
                for m in range(x.first, x.first + x.count):
                    split_stem_chords(st, m)

    if rhythm is not None:
        from choirscan.rhythm import repair  # noqa: PLC0415  (rhythm imports this module)

        found = repair(parts, staves, spans, starts)
        rhythm.shifts.update(found.shifts)
        rhythm.unsure |= found.unsure
        rhythm.unsure_notes |= found.unsure_notes
        rhythm.fixed += found.fixed

    # Length of every output bar in whole notes, the longest of the staves in that system
    lengths: list[Fraction] = [Fraction(0)] * n_measures
    for s, sp in enumerate(spans):
        for k, x in sp.items():
            if k >= len(parts):
                continue
            part = parts[k]
            for st in (staff_of.get((k, i + 1)) for i in range(part.staves)):
                for j in range(x.count):
                    m = x.first + j
                    if st is None or m >= len(part.measures):
                        continue
                    ln = _measure_length(part, m, [n for n in st.notes if n.measure == m])
                    g = starts[s] + j
                    lengths[g] = max(lengths[g], Fraction(ln, part.divisions_by_measure[m] * 4))

    codes: list[str] = []
    for lines in slot_lines:
        for line in lines:
            for c in line:
                if c not in codes:
                    codes.append(c)

    def locate(code: str) -> list[tuple[int, int, list[str]] | None]:
        """Where a voice is in each system: (slot, staff no, singers on that staff)."""
        where: list[tuple[int, int, list[str]] | None] = []
        for sp in spans:
            hit = None
            for k in sorted(sp):
                if k >= len(slot_lines):
                    continue
                for li, line in enumerate(slot_lines[k]):
                    if code in line and hit is None:
                        hit = (k, li + 1, line)
            where.append(hit)
        return where

    # A voice labelled Tenor in some systems and Tenor 1, Tenor 2 in others (where it
    # divides) is one line through the score: Tenor 1 and Tenor 2 sing the Tenor bars
    # together, unless the music there divides too (then top and bottom notes).
    absorbed: dict[str, tuple[str, int, int]] = {}  # T1 -> (T, 0, 2)
    for parent in list(codes):
        kids = [c for c in codes if parent_code(c) == parent]
        if len(kids) < 2:
            continue
        mine = locate(parent)
        theirs = [locate(c) for c in kids]
        if any(h is not None and any(w[s] is not None for w in theirs) for s, h in enumerate(mine)):
            continue  # both in one system: keep them apart
        for i, c in enumerate(kids):
            absorbed[c] = (parent, i, len(kids))
        codes.remove(parent)

    plan: list[tuple[VoicePart, list[SourceNote], list[tuple[int, int, int] | None]]] = []
    for code in codes:
        where = locate(code)
        as_code = [code] * len(where)
        if code in absorbed:
            parent, sub_i, sub_n = absorbed[code]
            for s, h in enumerate(locate(parent)):
                if where[s] is None and h is not None:
                    where[s], as_code[s] = h, parent
        alone: list[list[SourceNote]] = []
        shared: list[list[SourceNote]] = []
        sources: list[tuple[int, int, int] | None] = [None] * n_measures
        for s, hit in enumerate(where):
            if hit is None:
                continue
            k, staff_no, line = hit
            x = spans[s][k]
            st = staff_of.get((k, staff_no))
            notes = [
                replace(n, measure=starts[s] + n.measure - x.first)
                for n in (st.notes if st else [])
                if x.first <= n.measure < x.first + x.count
            ]
            for j in range(x.count):
                sources[starts[s] + j] = (k, x.first + j, staff_no)
            if len(line) == 1 and as_code[s] == code:
                alone.append(notes)
            else:
                if len(line) == 1:
                    mine_line = notes
                else:
                    lines = _choose_lines(notes, len(line), line)
                    idx = line.index(as_code[s])
                    mine_line = lines[idx] if idx < len(lines) else []
                if as_code[s] != code:
                    # The undivided voice's bars, shared out among its singers
                    parent, sub_i, sub_n = absorbed[code]
                    if len(line) == 1 and len({n.layer for n in mine_line}) > 1 and split_count(mine_line) == 1:
                        mine_line = _choose_lines(mine_line, 1)[0]
                    mine_line = split_lines(mine_line, sub_n)[sub_i]
                shared.append(mine_line)
        alone_notes = [n for ch in alone for n in ch]
        shared_notes = [n for ch in shared for n in ch]
        slots = [h[0] if h else None for h in where]
        if is_keyboard(code):
            # Every note of the staff, all layers and chords: a pianist plays them all
            plan.append((VoicePart(code, code, slots), alone_notes + shared_notes, sources))
            continue
        # A voice divides where its own line has chords (div.), alone on a staff or sharing it
        # (stems up to the tenors, with two noteheads on one stem); in other bars every
        # sub-part sings the one line
        k_split = split_count(alone_notes + shared_notes)
        if k_split > 1:
            subs = split_lines(alone_notes + shared_notes, k_split)
            for sub_code, sub in zip(split_codes(code, k_split), subs):
                plan.append((VoicePart(sub_code, code, slots), sub, sources))
        else:
            if alone_notes:
                alone_notes = _choose_lines(alone_notes, 1)[0] if len({n.layer for n in alone_notes}) > 1 else alone_notes
            plan.append((VoicePart(code, code, slots), alone_notes + shared_notes, sources))

    score = ET.Element("score-partwise", version="4.0")
    part_list = ET.SubElement(score, "part-list")
    for i, (vp, _, _) in enumerate(plan):
        sp = ET.SubElement(part_list, "score-part", id=f"P{i + 1}")
        ET.SubElement(sp, "part-name").text = voice_name(vp.code)
        ET.SubElement(sp, "part-abbreviation").text = vp.code
        if is_keyboard(vp.code):
            si = ET.SubElement(sp, "score-instrument", id=f"P{i + 1}-I1")
            ET.SubElement(si, "instrument-name").text = "Piano" if vp.code.startswith("Pno") else "Organ"
            mi = ET.SubElement(sp, "midi-instrument", id=f"P{i + 1}-I1")
            ET.SubElement(mi, "midi-program").text = str(KEYBOARD[vp.code][1])

    state_cache: dict[tuple[int, int], list[dict[str, ET.Element]]] = {}

    def state(k: int, staff_no: int) -> list[dict[str, ET.Element]]:
        if (k, staff_no) not in state_cache:
            state_cache[(k, staff_no)] = _staff_state(parts[k], staff_no)
        return state_cache[(k, staff_no)]

    for index, (vp, line_notes, sources) in enumerate(plan):
        part_el = ET.SubElement(score, "part", id=f"P{index + 1}")
        line = sorted(line_notes, key=lambda n: (n.measure, n.onset, -(n.midi or 0)))
        divisions = next((parts[s[0]].divisions_by_measure[s[1]] for s in sources if s), 1)
        prev_src: tuple[int, int] | None = None
        for g in range(n_measures):
            measure_el = ET.SubElement(part_el, "measure", number=str(g + 1))
            src = sources[g]
            out_attrs: ET.Element | None = None
            src_measure = None
            if src is not None:
                k, m, staff_no = src
                src_measure = parts[k].measures[m] if m < len(parts[k].measures) else None
                divisions = parts[k].divisions_by_measure[min(m, len(parts[k].divisions_by_measure) - 1)]
                if (k, staff_no) != prev_src and m < len(parts[k].measures):
                    # Moved to another staff (or the first bar): restate everything in force there
                    out_attrs = ET.Element("attributes")
                    here = merged_attributes(parts[k].measures[m])
                    for tag in ("divisions", "key", "time", "clef"):
                        e = state(k, staff_no)[m].get(tag)
                        # The time in force isn't restated, only one printed in this bar
                        if tag == "time" and g > 0 and (here is None or here.find("time") is None):
                            continue
                        if e is not None:
                            out_attrs.append(copy.deepcopy(e))
                    if g > 0 and out_attrs.find("divisions") is None:
                        ET.SubElement(out_attrs, "divisions").text = str(divisions)
                elif src_measure is not None:
                    attrs = merged_attributes(src_measure)
                    out_attrs = _attributes_for_staff(attrs, staff_no) if attrs is not None else None
                prev_src = (k, staff_no)
            elif g == 0:
                out_attrs = ET.Element("attributes")
            if g == 0:
                out_attrs = _with_defaults(out_attrs, vp.code, divisions)
            if out_attrs is not None and len(out_attrs):
                children = sorted(list(out_attrs), key=lambda e: ATTR_ORDER.get(e.tag, 9))
                for c in list(out_attrs):
                    out_attrs.remove(c)
                for c in children:
                    out_attrs.append(c)
                measure_el.append(out_attrs)
            if src_measure is not None:
                for bl in src_measure.findall("barline"):
                    if bl.get("location") == "left":
                        measure_el.append(copy.deepcopy(bl))
            bar_len = int(lengths[g] * divisions * 4)
            content = [n for n in line if n.measure == g]
            if not content:
                measure_el.append(_rest(bar_len or divisions * 4, divisions, whole_measure=True))
            elif is_keyboard(vp.code):
                _write_layers(measure_el, content, bar_len, divisions)
            else:
                t = 0
                last_onset = -1
                for n in content:
                    if n.is_grace:
                        measure_el.append(_clean_note(n.element, keep_chord=False))
                        continue
                    if n.onset == last_onset:
                        # Several notes at once in a one-singer line (divisi): keep as a chord
                        el = _clean_note(n.element, keep_chord=True)
                        if el.find("chord") is None:
                            el.insert(0, ET.Element("chord"))
                        measure_el.append(el)
                        continue
                    if n.onset > t:
                        measure_el.append(_rest(n.onset - t, divisions))
                        t = n.onset
                    elif n.onset < t:
                        # Overlap inside a layer: skip, a line must be sequential
                        continue
                    measure_el.append(_clean_note(n.element, keep_chord=False))
                    last_onset = n.onset
                    t = n.onset + n.duration
                if bar_len and t < bar_len:
                    measure_el.append(_rest(bar_len - t, divisions))
            if src_measure is not None:
                for bl in src_measure.findall("barline"):
                    if bl.get("location") != "left":
                        measure_el.append(copy.deepcopy(bl))
        _lower_tenor_treble(part_el, vp.code)
    return score, warnings, [vp for vp, _, _ in plan]


def build_voice_score(
    root: ET.Element, layout: list[list[str]]
) -> tuple[ET.Element, list[str], list[VoicePart]]:
    """The same layout on every system, read by homr as one part per staff (or grand staff)."""
    parts, _ = read_parts(root)
    slot_lines: list[list[list[str]]] = []
    i = 0
    for p in parts:
        slot_lines.append([list(layout[j]) if j < len(layout) else [] for j in range(i, i + p.staves)])
        i += p.staves
    warnings = []
    if i != len(layout):
        warnings.append(f"Expected {len(layout)} staves per system but read {i}; voices may be mixed up.")
    spans = [{k: Slot(0, len(p.measures)) for k, p in enumerate(parts)}]
    score, more, voices = build_mapped(root, slot_lines, spans)
    return score, warnings + more, voices


def measure_count(score: ET.Element) -> int:
    return max((len(p.findall("measure")) for p in score.findall("part")), default=0)


def note_at(part: ET.Element, measure: int, onset: Fraction) -> ET.Element | None:
    """The note of a one-line part that starts at `onset` (whole notes) in bar `measure`, if any."""
    measures = part.findall("measure")
    if measure >= len(measures):
        return None
    divisions = None
    for i in range(measure, -1, -1):
        a = merged_attributes(measures[i])
        d = a.findtext("divisions") if a is not None else None
        if d:
            divisions = int(d)
            break
    if divisions is None:
        return None
    target = onset * divisions * 4
    t = 0
    best = None
    best_d = None
    for n in measures[measure].findall("note"):
        if n.find("chord") is not None or n.find("grace") is not None:
            continue
        dur = int(n.findtext("duration", "0"))
        if n.find("rest") is None:
            d = abs(t - target)
            if best_d is None or d < best_d:
                best, best_d = n, d
        t += dur
    # Accept only a near hit (within a 16th note)
    if best is not None and best_d is not None and best_d <= divisions / 4:
        return best
    return None


def trim(score: ET.Element, start: int, count: int) -> ET.Element:
    """Keeps bars start..start+count-1 (0-based) and renumbers them from 1."""
    out = copy.deepcopy(score)
    for part in out.findall("part"):
        measures = part.findall("measure")
        state: dict[str, ET.Element] = {}
        for i, m in enumerate(measures):
            attrs = m.find("attributes")
            if attrs is not None:
                for child in attrs:
                    state[child.tag] = copy.deepcopy(child)
            if i == start and state:
                if attrs is None:
                    attrs = ET.Element("attributes")
                    m.insert(0, attrs)
                for tag in ("divisions", "key", "time", "clef"):
                    if attrs.find(tag) is None and tag in state:
                        attrs.append(copy.deepcopy(state[tag]))
                # keep MusicXML element order
                children = sorted(list(attrs), key=lambda e: ATTR_ORDER.get(e.tag, 9))
                for c in list(attrs):
                    attrs.remove(c)
                for c in children:
                    attrs.append(c)
        # The tempo in force at the first kept bar (see tempo.py)
        from choirscan.tempo import carry_into  # noqa: PLC0415

        carry_into(measures, start)
        for i, m in enumerate(measures):
            if i < start or i >= start + count:
                part.remove(m)
        for k, m in enumerate(part.findall("measure")):
            m.set("number", str(k + 1))
            # A shortened first bar is a pickup
            if k == 0:
                m.attrib.pop("implicit", None)
    return out
