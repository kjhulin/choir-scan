"""Reads the printed tempo of a section from the OCR words.

A tempo mark sits just above a staff, usually at the start of a system: a metronome
mark ("♩ = 96", "q = 120", "♩. = 60", "c. 72") and/or a tempo word ("Andante",
"Allegro moderato", "Slowly"). ML Kit reads the note sign as all sorts of things
("J", "•", "d", or nothing at all), so the unit it stands for is taken from the time
signature unless the sign is clear: in 6/8 it's a dotted quarter, in 2/2 a half.

Changes without a number (rit., rall., accel., a tempo, Tempo I, meno/più mosso)
are read too, at the note they stand over.

Every mark found is written into the first part of the score as a MusicXML
<direction> at the bar (and note) it stands over: a tempo with <sound tempo="...">
(quarter notes per minute), a change as its words. The player starts at the tempo of
the section's first bar and follows the changes (player/PracticeScore.kt, TempoMap).
"""

from __future__ import annotations

import copy
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any

# Typical speeds of tempo words, in beats per minute (quarter notes in 4/4)
TERMS: dict[str, float] = {
    "grave": 40,
    "largo": 50,
    "larghetto": 63,
    "lento": 56,
    "adagio": 70,
    "adagietto": 76,
    "andante": 80,
    "andante moderato": 92,
    "andantino": 88,
    "maestoso": 84,
    "moderato": 108,
    "allegretto": 112,
    "allegro moderato": 116,
    "allegro": 132,
    "allegro vivace": 152,
    "vivace": 152,
    "vivo": 160,
    "presto": 176,
    "prestissimo": 200,
    # English, only when capitalised (lyrics are usually lower case mid-line)
    "very slowly": 50,
    "slowly": 63,
    "slow": 63,
    "gently": 72,
    "flowing": 88,
    "moderately slow": 80,
    "moderately": 100,
    "moderately fast": 120,
    "steadily": 96,
    "brightly": 132,
    "lively": 138,
    "quickly": 144,
    "fast": 144,
}
ENGLISH = {
    "very slowly", "slowly", "slow", "gently", "flowing", "moderately slow", "moderately",
    "moderately fast", "steadily", "brightly", "lively", "quickly", "fast",
}

# Changes of speed without a number: (pattern on the phrase's words, kind, words printed)
CHANGES: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"^(?:(?:poco|molto|un poco)\s+)?(?:rit|ritard|ritardando|ritenuto|riten|rall|rallentando|allargando|allarg)\b\.?", re.I), "rit", ""),
    (re.compile(r"^(?:(?:poco|molto)\s+)?(?:accel|accelerando|stringendo|string)\b\.?", re.I), "accel", ""),
    (re.compile(r"^a\s+tempo\b", re.I), "atempo", "a tempo"),
    (re.compile(r"^tempo\s+(?:i|1|primo)\b", re.I), "primo", "Tempo I"),
    (re.compile(r"^(?:poco\s+)?meno\s+mosso\b", re.I), "slower", ""),
    (re.compile(r"^(?:poco\s+)?pi[uùü]\s+mosso\b", re.I), "faster", ""),
]

# What OCR makes of the note sign before "="
# ("d" is not here: ML Kit reads a quarter note as "d" too, so the time signature decides)
HALF_SIGNS = {"𝅗𝅥", "h", "o"}
EIGHTH_SIGNS = {"♪", "𝅘𝅥𝅮", "e", "♫", "j)"}
QUARTER_SIGNS = {"♩", "𝅘𝅥", "q"}

METRONOME = re.compile(
    r"(?P<sign>[^\s=\d]{0,4}?)\s*(?P<dot>[.·])?\s*=\s*(?:(?:c|ca|circa)\.?\s*)?(?P<n>\d{2,3})(?!\d)",
    re.IGNORECASE,
)
MM_ONLY = re.compile(r"\bM\.?\s?M\.?\s*(?P<n>\d{2,3})(?!\d)")


@dataclass
class Word:
    index: int
    text: str
    left: float
    top: float
    right: float
    bottom: float

    @property
    def cy(self) -> float:
        return (self.top + self.bottom) / 2

    @property
    def height(self) -> float:
        return self.bottom - self.top


@dataclass
class Mark:
    """A tempo mark read from one phrase of words."""

    quarters: float  # quarter notes per minute
    words: list[Word]
    term: str | None = None  # the tempo word(s) as printed, e.g. "Andante tranquillo"
    unit: str | None = None  # metronome beat unit: quarter, half, eighth; None if none printed
    dotted: bool = False
    per_minute: int | None = None  # the printed metronome number
    bar: int = -1  # 0-based bar of the per-voice score it stands over
    onset: float = 0.0  # where in the bar it starts, in quarter notes
    # "set" (a tempo, quarters), or a change without a number: "rit", "accel", "atempo",
    # "primo" (Tempo I), "slower" (meno mosso), "faster" (più mosso)
    kind: str = "set"

    @property
    def rank(self) -> int:
        return 3 if self.per_minute is not None else 2 if self.kind == "set" else 1

    @property
    def left(self) -> float:
        return min(w.left for w in self.words)

    @property
    def top(self) -> float:
        return min(w.top for w in self.words)

    @property
    def bottom(self) -> float:
        return max(w.bottom for w in self.words)

    @property
    def cy(self) -> float:
        return (self.top + self.bottom) / 2


def _phrases(words: list[Word]) -> list[list[Word]]:
    """Words on one line that are close together (a big gap starts a new phrase)."""
    if not words:
        return []
    heights = sorted(w.height for w in words)
    median = heights[len(heights) // 2]
    rows: list[list[Word]] = []
    for w in sorted(words, key=lambda w: w.cy):
        if rows and abs(w.cy - sum(x.cy for x in rows[-1]) / len(rows[-1])) <= 0.5 * median:
            rows[-1].append(w)
        else:
            rows.append([w])
    out: list[list[Word]] = []
    for row in rows:
        row.sort(key=lambda w: w.left)
        phrase = [row[0]]
        for w in row[1:]:
            if w.left - phrase[-1].right > 2.5 * max(median, phrase[-1].height):
                out.append(phrase)
                phrase = []
            phrase.append(w)
        out.append(phrase)
    return out


def _norm(text: str) -> str:
    return re.sub(r"[^\w ]", "", text.lower()).strip()


def _term(phrase: list[Word]) -> tuple[str, float, int] | None:
    """The tempo word(s) a phrase starts with: (canonical, bpm, words used)."""
    for n in (2, 1):
        if len(phrase) < n:
            continue
        key = " ".join(_norm(w.text) for w in phrase[:n])
        if key in TERMS:
            if key in ENGLISH and not phrase[0].text.strip()[:1].isupper():
                return None
            return key, TERMS[key], n
    return None


def _unit(sign: str) -> str | None:
    s = sign.strip("([{ ").lower()
    if s in QUARTER_SIGNS:
        return "quarter"
    if s in HALF_SIGNS:
        return "half"
    if s in EIGHTH_SIGNS:
        return "eighth"
    return None


def beat_of(beats: int, beat_type: int) -> tuple[str, bool]:
    """The beat a metronome mark usually counts in this time signature."""
    if beat_type == 8 and beats % 3 == 0 and beats > 3:
        return "quarter", True
    if beat_type == 2:
        return "half", False
    return "quarter", False


QUARTERS_PER = {"half": 2.0, "quarter": 1.0, "eighth": 0.5}


def read_change(phrase: list[Word]) -> Mark | None:
    """A change of speed with no number: rit., accel., a tempo, Tempo I, meno/più mosso."""
    text = " ".join(w.text for w in phrase)
    if len(phrase) > 5:
        return None
    for pattern, kind, shown in CHANGES:
        m = pattern.match(text)
        if m:
            printed = shown or m.group(0).strip()
            if kind == "rit" and not printed.endswith(".") and len(printed.split()[-1]) <= 6:
                printed += "."
            return Mark(quarters=0.0, words=phrase, term=printed, kind=kind)
    return None


def read_phrase(phrase: list[Word], beats: int = 4, beat_type: int = 4) -> Mark | None:
    """The tempo a phrase of words gives, if it is a tempo mark."""
    while phrase and phrase[0].text.isdigit():
        phrase = phrase[1:]  # a bar number printed before it
    if not phrase:
        return None
    text = " ".join(w.text for w in phrase)
    change = read_change(phrase)
    if change is not None:
        return change
    term = _term(phrase)
    m = METRONOME.search(text)
    if m is not None:
        # A metronome mark has at most a short note sign before "=" ("J", "♩.", "M.M.")
        bare = m.group("sign").strip("([{ ")
        if len(bare) > 2 and not re.fullmatch(r"m\.?m\.?", bare, re.IGNORECASE):
            m = None
    mm = MM_ONLY.search(text) if m is None else None
    found = m or mm
    number = int(found.group("n")) if found else None
    if number is not None and not 30 <= number <= 300:
        number, found = None, None
    if number is None and term is None:
        return None
    if number is None and len(phrase) > 4:
        return None  # a long line that starts with "Slowly": lyrics, not a tempo mark

    unit: str | None = None
    dotted = False
    if number is not None:
        sign = m.group("sign") if m is not None else ""
        has_dot = m is not None and bool(m.group("dot") or sign.endswith("."))
        if re.fullmatch(r"m\.?m\.?", sign.strip("([{ ") + (m.group("dot") or "" if m else ""), re.IGNORECASE):
            sign, has_dot = "", False
        unit = _unit(sign.rstrip("."))
        if unit is not None:
            dotted = has_dot
        else:
            # The sign wasn't read clearly: the beat of the time signature
            unit, dotted = beat_of(beats, beat_type)
            dotted = dotted or (has_dot and unit == "quarter")
        quarters = number * QUARTERS_PER[unit] * (1.5 if dotted else 1.0)
    else:
        assert term is not None
        b_unit, b_dotted = beat_of(beats, beat_type)
        # A tempo word gives a speed of the beat; beats are longer in compound or cut time
        quarters = term[1] * (1.125 if b_dotted else 1.5 if b_unit == "half" else 1.0)

    # The words printed before the metronome number ("Andante tranquillo")
    prefix = text[: found.start()] if found else text
    named = [t for t in prefix.split() if re.fullmatch(r"[A-Za-zÀ-ÿ']+[,.]?", t)]
    term_text = " ".join(named[:4]).strip(" ,") if term is not None else None
    return Mark(
        quarters=quarters,
        words=phrase,
        term=term_text or (term[0].capitalize() if term else None),
        unit=unit,
        dotted=dotted,
        per_minute=number,
    )


def find(rec: Any, words_in: list[dict[str, Any]], beats: int = 4, beat_type: int = 4) -> list[Mark]:
    """Tempo marks standing just above a staff, each with the bar it starts at.

    `rec` is the pipeline's Recognition (staff boxes and note anchors, in the same
    pixels as the words). Returns the marks sorted by bar, at most one per bar.
    """
    words = [
        Word(i, str(w["text"]), float(w["left"]), float(w["top"]), float(w["right"]), float(w["bottom"]))
        for i, w in enumerate(words_in)
        if str(w.get("text", "")).strip()
    ]
    boxes = [b for b in rec.staffs if b.system >= 0]
    if not boxes:
        return []
    by_bar: dict[int, Mark] = {}
    for phrase in _phrases(words):
        mark = read_phrase(phrase, beats, beat_type)
        if mark is None:
            continue
        box = _staff_below(mark, boxes)
        if box is None:
            continue
        mark.bar = _bar_at(rec, box, mark.left)
        if mark.bar < 0:
            continue
        if mark.kind != "set":
            mark.onset = _onset_at(rec, box, mark.bar, mark.left)
        old = by_bar.get(mark.bar)
        # A metronome number beats a tempo word, which beats rit. and the like; else the
        # higher one (above the choir, not the organ)
        if old is None or mark.rank > old.rank or (mark.rank == old.rank and mark.top < old.top):
            by_bar[mark.bar] = mark
    return [by_bar[k] for k in sorted(by_bar)]


def _staff_below(mark: Mark, boxes: list[Any]) -> Any:
    """The staff a mark stands over: the nearest one below it, closer than the one above."""
    over = [b for b in boxes if b.left - 0.05 * (b.right - b.left) <= mark.left <= b.right]
    below = [b for b in over if b.top >= mark.cy]
    if not below:
        return None
    box = min(below, key=lambda b: b.top)
    staff = (box.bottom - box.top) / (2.6 if box.staves == 2 else 1)
    gap = box.top - mark.bottom
    if gap > 2.5 * staff:
        return None
    above = [b for b in over if b.bottom <= mark.cy]
    if above:
        prev = max(above, key=lambda b: b.bottom)
        if mark.top - prev.bottom < gap:
            return None  # under the staff above: lyrics or a direction of that staff
    return box


def _bar_at(rec: Any, box: Any, x: float) -> int:
    """The bar of `box`'s system that starts at or just after x (the first if x is before it)."""
    starts: dict[int, float] = {}
    for a in rec.anchors:
        if a.system != box.system:
            continue
        g = rec.global_measure(a.part, a.system, a.measure)
        if g is not None:
            starts[g] = min(starts.get(g, a.x), a.x)
    if not starts or box.system >= len(rec.spans):
        return -1
    first = rec.system_starts[box.system]  # bars of rests have no anchors, so not min(starts)
    staff = (box.bottom - box.top) / (2.6 if box.staves == 2 else 1)
    if x < box.left + 6 * staff:
        return first  # at the start of the system, over the clef and key
    before = [g for g, sx in starts.items() if sx <= x + 1.5 * staff]
    return max(before) if before else first


def _onset_at(rec: Any, box: Any, bar: int, x: float) -> float:
    """Where in `bar` a mark starting at x stands: the note it is over, in quarter notes."""
    notes = []
    for a in rec.anchors:
        if a.system == box.system and rec.global_measure(a.part, a.system, a.measure) == bar:
            notes.append((float(a.onset) * 4, a.x))
    if not notes:
        return 0.0
    staff = (box.bottom - box.top) / (2.6 if box.staves == 2 else 1)
    after = [n for n in notes if n[1] >= x - 0.7 * staff]
    if not after:
        return max(o for o, _ in notes)
    onset, nx = min(after, key=lambda n: n[1])
    return 0.0 if nx <= min(n[1] for n in notes) else onset


def direction(mark: Mark) -> ET.Element:
    """<direction> with the printed words and metronome, and the tempo to play."""
    d = ET.Element("direction", placement="above")
    if mark.term:
        dt = ET.SubElement(d, "direction-type")
        ET.SubElement(dt, "words", {"font-weight": "bold"}).text = mark.term
    if mark.per_minute is not None and mark.unit is not None:
        dt = ET.SubElement(d, "direction-type")
        met = ET.SubElement(dt, "metronome")
        ET.SubElement(met, "beat-unit").text = mark.unit
        if mark.dotted:
            ET.SubElement(met, "beat-unit-dot")
        ET.SubElement(met, "per-minute").text = str(mark.per_minute)
    if mark.kind == "set":
        ET.SubElement(d, "sound", tempo=f"{mark.quarters:g}")
    return d


def insert_at_start(measure: ET.Element, el: ET.Element) -> None:
    """Puts `el` before the bar's notes, after its <attributes>."""
    i = 0
    children = list(measure)
    while i < len(children) and children[i].tag in ("print", "attributes"):
        i += 1
    measure.insert(i, el)


def write(score: ET.Element, marks: list[Mark]) -> None:
    """Writes the marks into the first part of the score."""
    part = score.find("part")
    if part is None:
        return
    measures = part.findall("measure")
    divisions = 1
    for i, m in enumerate(measures):
        d = m.findtext("attributes/divisions")
        if d and d.strip().isdigit():
            divisions = int(d)
        for mark in marks:
            if mark.bar == i:
                insert_at(m, direction(mark), round(mark.onset * divisions))


def insert_at(measure: ET.Element, el: ET.Element, at: int) -> None:
    """Puts `el` before the first note that starts at or after `at` divisions into the bar."""
    if at <= 0:
        insert_at_start(measure, el)
        return
    t = 0
    for i, child in enumerate(list(measure)):
        if child.tag == "backup":
            measure.insert(i, el)  # the end of the first layer
            return
        if child.tag == "forward":
            t += int(child.findtext("duration", "0"))
        elif child.tag == "note" and child.find("chord") is None and child.find("grace") is None:
            if t >= at:
                measure.insert(i, el)
                return
            t += int(child.findtext("duration", "0"))
    measure.append(el)


def time_signature(score: ET.Element) -> tuple[int, int]:
    t = score.find("part/measure/attributes/time")
    try:
        return int(t.findtext("beats", "4")), int(t.findtext("beat-type", "4"))  # type: ignore[union-attr]
    except (AttributeError, ValueError):
        return 4, 4


def tempo_of(el: ET.Element) -> float | None:
    """The tempo a <direction> or <sound> sets, if any."""
    s = el if el.tag == "sound" else el.find("sound")
    if s is None:
        return None
    try:
        return float(s.get("tempo", ""))
    except ValueError:
        return None


def carry_into(measures: list[ET.Element], start: int) -> None:
    """Copies the last tempo set before bar `start` into it, unless it sets its own."""
    if not 0 < start < len(measures):
        return
    if any(tempo_of(el) is not None for el in measures[start] if el.tag in ("direction", "sound")):
        return
    last = None
    for m in measures[:start]:
        for el in m:
            if el.tag in ("direction", "sound") and tempo_of(el) is not None:
                last = el
    if last is not None:
        insert_at_start(measures[start], copy.deepcopy(last))
