"""Rhythm repair: bars that don't add up are fixed from the other parts, no models needed."""
import os
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
from choirscan.rhythm import RhythmFixes  # noqa: E402
from choirscan.voices import build_mapped  # noqa: E402

@dataclass
class Span:  # as choirscan.pipeline.Span, which needs homr to import
    first: int
    count: int


@dataclass
class NoteAnchor:  # the fields of choirscan.pipeline.NoteAnchor that the repair uses
    part: int
    position: str
    system: int
    measure: int
    onset: Fraction
    x: float
    y: float
    confidence: float = 1.0


TYPES = {1: "eighth", 2: "quarter", 4: "half", 8: "whole"}  # divisions = 2 per quarter


def n(step, octave, dur, voice=1, dot=False, chord=False, staff=1):
    base = dur * 2 // 3 if dot else dur
    return (f"<note>{'<chord/>' if chord else ''}<pitch><step>{step}</step><octave>{octave}</octave></pitch>"
            f"<duration>{dur}</duration><voice>{voice}</voice><type>{TYPES[base]}</type>{'<dot/>' if dot else ''}"
            f"<staff>{staff}</staff></note>")


def r(dur, voice=1, staff=1):
    return f"<note><rest/><duration>{dur}</duration><voice>{voice}</voice><type>{TYPES[dur]}</type><staff>{staff}</staff></note>"


def back(dur):
    return f"<backup><duration>{dur}</duration></backup>"


def part(pid, bars, clef=("G", 2)):
    out = f'<part id="{pid}">'
    for i, body in enumerate(bars):
        attrs = ""
        if i == 0:
            attrs = (f"<attributes><divisions>2</divisions><key><fifths>-2</fifths></key><time><beats>4</beats>"
                     f"<beat-type>4</beat-type></time><clef><sign>{clef[0]}</sign><line>{clef[1]}</line></clef></attributes>")
        out += f'<measure number="{i + 1}">{attrs}{body}</measure>'
    return out + "</part>"


def score(parts):
    pl = "".join(f'<score-part id="{p[0]}"><part-name>{p[0]}</part-name></score-part>' for p in parts)
    return ET.fromstring(f'<score-partwise version="4.0"><part-list>{pl}</part-list>{"".join(part(*p) for p in parts)}</score-partwise>')


def bar_lengths(sc):
    out = []
    for p in sc.findall("part"):
        lens = []
        for m in p.findall("measure"):
            t, best = 0, 0
            for el in m:
                if el.tag == "backup":
                    t -= int(el.findtext("duration"))
                elif el.tag == "note" and el.find("chord") is None:
                    t += int(el.findtext("duration"))
                    best = max(best, t)
            lens.append(best)
        out.append(lens)
    return out


def voice_rhythm(sc, i, bar=0):
    m = sc.findall("part")[i].findall("measure")[bar]
    return [("R" if e.find("rest") is not None else e.findtext("pitch/step")) + ("." if e.find("dot") is not None else "")
            + str(e.findtext("duration")) for e in m.findall("note")]


# ---- Context: a choir line and the piano read right; one line misses a dot, one has an invented rest
good_voice = n("G", 4, 6, dot=True) + n("A", 4, 1) + n("B", 4, 1)          # dotted half, 2 eighths
missing_dot = n("G", 3, 4) + n("A", 3, 1) + n("B", 3, 1)                     # dot missed: 3 beats
piano = (r(2) + n("D", 5, 1) + n("E", 5, 1) + n("E", 5, 4) + back(8)          # layer 1: 4 beats
         + r(1, 2) + n("B", 4, 1, 2) + r(1, 2) + n("D", 5, 2, 2) + r(2, 2) + n("D", 5, 2, 2) + n("D", 5, 1, 2))  # 5 beats
left = n("G", 2, 4) + n("F", 3, 2) + r(2) + n("B", 3, 2)                     # invented rest: 5 beats
xml = score([("P1", [good_voice]), ("P2", [missing_dot], ("F", 4)), ("P3", [piano]), ("P4", [left], ("F", 4))])
spans = [{k: Span(0, 1) for k in range(4)}]
lines = [[["S"]], [["B"]], [["PnoR"]], [["PnoL"]]]

before, _, _ = build_mapped(xml, lines, spans)
assert bar_lengths(before) == [[10]] * 4, bar_lengths(before)  # everyone padded to the longest line

fixes = RhythmFixes()
after, _, _ = build_mapped(score([("P1", [good_voice]), ("P2", [missing_dot], ("F", 4)), ("P3", [piano]),
                                  ("P4", [left], ("F", 4))]), lines, spans, fixes)
assert bar_lengths(after) == [[8]] * 4, bar_lengths(after)
assert voice_rhythm(after, 1) == ["G.6", "A1", "B1"], voice_rhythm(after, 1)
assert voice_rhythm(after, 3) == ["G4", "F2", "B2"], voice_rhythm(after, 3)
# The bass's missing dot and the left hand's invented rest match the others exactly: trusted.
# The piano's inner voice can be repaired more than one way: in time, but marked for checking.
assert fixes.fixed == 2, fixes
assert not fixes.unsure and {(k, m) for k, m, _, _ in fixes.unsure_notes} == {(2, 0)}, fixes
# The bass's A moved from beat 3 to beat 4: its position on the image follows
assert fixes.shifts[(1, 0, Fraction(1, 2))] == Fraction(3, 4), fixes.shifts
a = NoteAnchor(1, "upper", 0, 0, Fraction(1, 2), 10.0, 20.0, 0.9)
fixes.apply_to([a])
assert a.onset == Fraction(3, 4) and a.confidence == 0.9
print("PASS: rhythm from context")

# ---- No context, one staff: its only line misses a dot in a middle bar -> best guess, flagged
full = n("G", 4, 4) + n("A", 4, 4)
short = n("G", 4, 4) + n("A", 4, 1) + n("B", 4, 1)
xml = score([("P1", [full, short, full])])
fixes = RhythmFixes()
sc, warnings, _ = build_mapped(xml, [[["S"]]], [{0: Span(0, 3)}], fixes)
assert bar_lengths(sc) == [[8, 8, 8]], bar_lengths(sc)
assert voice_rhythm(sc, 0, 1) == ["G.6", "A1", "B1"], voice_rhythm(sc, 0, 1)
assert fixes.unsure_notes == {(0, 1, 1, Fraction(0))} | {(0, 1, 1, Fraction(3, 4)), (0, 1, 1, Fraction(7, 8))}, fixes
a = NoteAnchor(0, "upper", 0, 1, Fraction(0), 1.0, 1.0, 0.9)
fixes.apply_to([a])
assert a.confidence == 0.5
print("PASS: best guess flagged")

# ---- Two staves agree on a short middle bar: kept as written, flagged for checking
xml = score([("P1", [full, short, full]), ("P2", [full, short, full])])
fixes = RhythmFixes()
sc, _, _ = build_mapped(xml, [[["S"]], [["A"]]], [{0: Span(0, 3), 1: Span(0, 3)}], fixes)
assert voice_rhythm(sc, 0, 1) == ["G4", "A1", "B1"], voice_rhythm(sc, 0, 1)
assert fixes.unsure == {(0, 1), (1, 1)} and not fixes.shifts, fixes
print("PASS: agreeing staves kept and flagged")

# ---- A pickup bar, short in every part, is left alone; complete bars are untouched
pickup = n("D", 4, 2)
xml = score([("P1", [pickup, full]), ("P2", [pickup, full])])
fixes = RhythmFixes()
sc, _, _ = build_mapped(xml, [[["S"]], [["A"]]], [{0: Span(0, 2), 1: Span(0, 2)}], fixes)
assert bar_lengths(sc) == [[2, 8]] * 2, bar_lengths(sc)
assert not fixes.unsure and not fixes.fixed and not fixes.shifts
print("PASS: pickup kept")

# ---- A bar split across a line break (3 beats + 1 beat in every part) is left alone
three = n("G", 4, 4) + n("A", 4, 2)
one = n("B", 4, 2)
xml = score([("P1", [full, three, one, full]), ("P2", [full, three, one, full])])
fixes = RhythmFixes()
sc, _, _ = build_mapped(xml, [[["S"]], [["A"]]], [{0: Span(0, 4), 1: Span(0, 4)}], fixes)
assert bar_lengths(sc) == [[8, 6, 2, 8]] * 2, bar_lengths(sc)
assert not fixes.unsure and not fixes.shifts, fixes
print("PASS: split bar kept")

# ---- A piano right hand with two voices (stems up and down, the lower one with its own rests),
# as homr wrote Cold Winter's Night bar 56: one shared timeline with backups that puts the lower
# voice's last chords after the upper voice's half note, and the left hand's last two notes late.
# Each voice adds up on its own (homr's slot, upper / upper2, says which notes are which).
def pn(step, octave, dur, voice, pos, chord=False, staff=1):
    return n(step, octave, dur, voice, chord=chord, staff=staff).replace("<note>", f'<note homr-position="{pos}">', 1)


def pr(dur, voice, pos, staff=1):
    return r(dur, voice, staff).replace("<note>", f'<note homr-position="{pos}">', 1)


def fwd(dur):
    return f"<forward><duration>{dur}</duration></forward>"


def chord(dur, pos="upper2", voice=2):
    return pn("G", 3, dur, voice, pos) + pn("B", 3, dur, voice, pos, chord=True) + pn("D", 4, dur, voice, pos, chord=True)


rh = (pr(1, 2, "upper2") + back(1) + pr(2, 1, "upper") + back(2) + pn("G", 2, 4, 5, "lower", staff=2) + back(3)
      + chord(1) + pr(1, 2, "upper2") + back(1) + pn("D", 4, 1, 1, "upper") + chord(1) + back(1)
      + pn("E", 4, 1, 1, "upper") + chord(2) + back(2) + pn("E", 4, 4, 1, "upper") + back(2)
      + pn("A", 2, 2, 5, "lower", staff=2) + chord(2) + pn("B", 2, 2, 5, "lower", staff=2) + chord(1))

def piano_score(bar):
    sc = score([("P1", [good_voice]), ("P2", [bar])])
    attrs = sc.find("part[@id='P2']/measure/attributes")
    ET.SubElement(attrs, "staves").text = "2"
    clef2 = ET.SubElement(attrs, "clef", number="2")
    ET.SubElement(clef2, "sign").text = "F"
    ET.SubElement(clef2, "line").text = "4"
    return sc


plines = [[["S"]], [["PnoR"], ["PnoL"]]]
before, _, _ = build_mapped(piano_score(rh), plines, [{0: Span(0, 1), 1: Span(0, 1)}])
assert max(map(max, bar_lengths(before))) > 8, bar_lengths(before)  # 6.5 beats, as on the phone
fixes = RhythmFixes()
sc, _, _ = build_mapped(piano_score(rh), plines, [{0: Span(0, 1), 1: Span(0, 1)}], fixes)
assert bar_lengths(sc) == [[8], [8], [8]], bar_lengths(sc)
hands = {p.findtext("part-name"): p.get("id") for p in sc.iter("score-part")}


def timed(pid, staff=None):
    """(voice, onset, duration, pitch or R) of each note of a part's first bar."""
    m = sc.find(f"part[@id='{pid}']/measure")
    out, t, last = [], 0, 0
    for el in m:
        if el.tag == "backup":
            t -= int(el.findtext("duration"))
        elif el.tag == "forward":
            t += int(el.findtext("duration"))
        elif el.tag == "note":
            d = int(el.findtext("duration"))
            on = last if el.find("chord") is not None else t
            if el.find("chord") is None:
                last, t = t, t + d
                out.append((el.findtext("voice"), on, d, el.findtext("pitch/step") or "R"))
    return out


right = timed(hands["Piano right hand"])
upper = [x[1:] for x in right if x[0] == right[0][0]]
lower = [x[1:] for x in right if x[0] != right[0][0]]
assert upper == [(0, 2, "R"), (2, 1, "D"), (3, 1, "E"), (4, 4, "E")], right
# The lower voice: rest, chord, rest, then chords one after another. homr read one chord too
# many, so one rest goes (a guess, marked for checking) and the voice fills the bar.
assert sum(d for _, d, _ in lower) == 8 and [o for o, _, _ in lower] == sorted(o for o, _, _ in lower), right
left = timed(hands["Piano left hand"])
assert [x[1:] for x in left] == [(0, 4, "G"), (4, 2, "A"), (6, 2, "B")], left
assert fixes.fixed >= 2, fixes  # both hands re-timed voice by voice
print("PASS: two voices on one staff counted apart")

# ---- Two voices that already add up (a lower voice entering on beat 3 without a printed rest)
# are left exactly as homr timed them
ok = (pn("G", 4, 8, 1, "upper") + back(4) + pn("D", 4, 2, 2, "upper2") + pn("E", 4, 2, 2, "upper2"))
fixes = RhythmFixes()
sc, _, _ = build_mapped(piano_score(ok), [[["S"]], [["PnoR"]]], [{0: Span(0, 1), 1: Span(0, 1)}], fixes)
assert bar_lengths(sc) == [[8], [8]], bar_lengths(sc)
got = sorted(x[1:] for x in timed(sc.find("part-list/score-part[2]").get("id")))
assert got == [(0, 4, "R"), (0, 8, "G"), (4, 2, "D"), (6, 2, "E")], got  # the writer fills the lead-in
assert not fixes.fixed and not fixes.unsure, fixes
print("PASS: two voices that add up kept")

# ---- Kevin's phone, Parkinson's "Ave Maria" bar 30 (2026-12-09): the soprano's first quarter
# (sharing a stem column with the alto) was read as a half, so the bar was a beat too long (here:
# 5 quarters for 4). Shortening that note to a quarter makes the soprano start where the
# alto does: trusted, and the alto gets no padding rest.
alto = n("G", 4, 2) + n("A", 4, 2) + n("F", 4, 2) + n("G", 4, 2)
sop_half = n("B", 4, 4) + n("C", 5, 2) + n("A", 4, 2) + n("B", 4, 2)
xml = score([("P1", [sop_half]), ("P2", [alto])])
fixes = RhythmFixes()
sc, _, _ = build_mapped(xml, [[["S"]], [["A"]]], [{0: Span(0, 1), 1: Span(0, 1)}], fixes)
assert bar_lengths(sc) == [[8], [8]], bar_lengths(sc)
assert voice_rhythm(sc, 0) == ["B2", "C2", "A2", "B2"], voice_rhythm(sc, 0)
assert sc.find("part").find("measure").find("note").findtext("type") == "quarter"
assert fixes.fixed == 1 and not fixes.unsure and not fixes.unsure_notes, fixes
print("PASS: a note read as the wrong kind fixed from context")
