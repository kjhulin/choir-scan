"""Small checks of the repairs made to homr's reading: marked triplets, missed barlines, the
per-bar split of two singers on one staff, stray notes, bar numbers and ties
(choirscan.triplets, barlines, voices._choose_lines, strays, numbering, ties).
No models needed: homr's tokens are built by hand, shaped like what it reads on real pages."""
import os, sys
import xml.etree.ElementTree as ET
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
from choirscan import compat  # noqa: F401,E402
from homr import triplet_restoration as tr  # noqa: E402
from homr.transformer.vocabulary import EncodedSymbol  # noqa: E402
from choirscan import barlines, triplets  # noqa: E402
from choirscan.voices import SourceNote, _choose_lines  # noqa: E402


def note(kern, pitch, position, x, y):
    s = EncodedSymbol(f"note_{kern}", pitch, "_", "_", "_", position)
    s.image_coordinates = (float(x), float(y))
    return s


def bar(*chords):
    """Tokens of one bar: each chord is a list of notes, joined by "chord" tokens."""
    out = []
    for chord in chords:
        for i, s in enumerate(chord):
            if i:
                out.append(EncodedSymbol("chord"))
            out.append(s)
    out.append(EncodedSymbol("barline"))
    return out


def plain_bar(x0, y=1000):
    """A usual 4/4 bar on the lower staff: four quarters."""
    return bar(*[[note(4, "D3", "lower", x0 + 60 * i, y)] for i in range(4)])


def lengths(symbols):
    return [max((e for _, ns in tr._play(m) for _, e in ns), default=Fraction(0)) for m in tr._split_into_measures(symbols)]


def rhythms(symbols, position):
    return [s.rhythm for s in symbols if s.rhythm.startswith("note") and s.position == position]


# ---- Let It Snow bar 6: "for-ty de-" is three quarters in the time of two under a printed 3,
# then two quarters; homr read five plain quarters (a 5-beat bar) and its own restoration
# needs three triplets on a page before it trusts one it can't see marked.
up = lambda x: note(2, "E5", "upper", x, 760)  # noqa: E731
low = lambda x: note(4, "D3", "lower", x, 1000)  # noqa: E731
six = bar([up(470), low(470)], [low(510)], [low(572)], [up(638), low(613)], [low(670)])
symbols = plain_bar(100) + six + plain_bar(800)
assert lengths(symbols)[:3] == [1, Fraction(5, 4), 1], lengths(symbols)
mark = triplets.marks_from_words([{"text": "3", "left": 508, "top": 964, "right": 527, "bottom": 985}])
fixed, n = triplets.mark_triplets(symbols, mark)
assert n == 1, n
assert lengths(fixed)[:3] == [1, 1, 1], lengths(fixed)
# Only the three notes under the 3 (in this bar) became triplets
assert rhythms(fixed, "lower")[4:9] == ["note_6", "note_6", "note_6", "note_4", "note_4"], rhythms(fixed, "lower")
assert rhythms(fixed, "upper") == ["note_2", "note_2"]
# No mark, or a mark far from any note: nothing changes
assert triplets.mark_triplets(symbols, [])[0] is symbols
far = triplets.marks_from_words([{"text": "3", "left": 508, "top": 3000, "right": 527, "bottom": 3021}])
assert triplets.mark_triplets(symbols, far)[1] == 0
# A "3" in a bar that already adds up (a fingering, a bar number) changes nothing
ok_mark = triplets.marks_from_words([{"text": "3", "left": 150, "top": 964, "right": 170, "bottom": 985}])
assert triplets.mark_triplets(symbols, ok_mark)[1] == 0
assert triplets.marks_from_words([{"text": "13", "left": 0, "top": 0, "right": 1, "bottom": 1}]) == []
print("PASS: marked triplet read as plain notes")

# ---- Bar 37: the transformer read all five quarters as triplets (a short bar); only the
# three under the 3 are, on both staves
s_ = lambda x, kern=6: note(kern, "E5", "upper", x, 700)  # noqa: E731
t_ = lambda x, kern=6: note(kern, "C4", "lower", x, 930)  # noqa: E731
eager = bar(*[[s_(x), t_(x)] for x in (216, 285, 345, 401, 476)])
symbols = plain_bar(100) + eager + plain_bar(800)
assert lengths(symbols)[1] == Fraction(5, 6)
marks = triplets.marks_from_words([
    {"text": "3", "left": 268, "top": 663, "right": 291, "bottom": 687},
    {"text": "3", "left": 266, "top": 882, "right": 292, "bottom": 909},
])
fixed, n = triplets.mark_triplets(symbols, marks)
assert lengths(fixed)[1] == 1, lengths(fixed)
assert rhythms(fixed, "upper") == ["note_6"] * 3 + ["note_4"] * 2, rhythms(fixed, "upper")
assert rhythms(fixed, "lower")[4:9] == ["note_6"] * 3 + ["note_4"] * 2, rhythms(fixed, "lower")
print("PASS: over-eager triplets kept only under the 3")

# ---- A fermata read by OCR as "3" over a hymn's short bar (three quarters before a pickup,
# Bach BWV 102.7 bar 4): making them triplets would take the bar further from 4 beats.
short = bar(*[[note(4, "D3", "lower", 500 + 60 * i, 1000)] for i in range(3)])
symbols = plain_bar(100) + short + plain_bar(800)
fermata = triplets.marks_from_words([{"text": "3", "left": 540, "top": 880, "right": 597, "bottom": 947}])
fixed, n = triplets.mark_triplets(symbols, fermata)
assert n == 0 and lengths(fixed)[:3] == [1, Fraction(3, 4), 1], (n, lengths(fixed))
print("PASS: a 3 that would make a short bar shorter is not a triplet")

# ---- Missed barline: two 4/4 bars read as one 8-beat bar get their barline back
double = bar(*[[note(4, "D3", "lower", 300 + 50 * i, 1000)] for i in range(8)])
symbols = plain_bar(100) + double + plain_bar(800) + plain_bar(1100)
assert lengths(symbols)[:4] == [1, 2, 1, 1]
split, n = barlines.split_long_bars(symbols)
assert n == 1 and lengths(split)[:5] == [1, 1, 1, 1, 1], (n, lengths(split))
# A note held across the middle: not split
held = bar([note(4, "D3", "lower", 300, 1000)], [note(2, "D3", "lower", 350, 1000)],
           [note(2, "D3", "lower", 400, 1000)], [note(2, "D3", "lower", 450, 1000)], [note(4, "D3", "lower", 500, 1000)])
assert barlines.split_long_bars(plain_bar(100) + held + plain_bar(800) + plain_bar(1100))[1] == 0
# A bar a beat and a half too long is some other misreading: left alone
odd = bar(*[[note(4, "D3", "lower", 300 + 50 * i, 1000)] for i in range(6)])
assert barlines.split_long_bars(plain_bar(100) + odd + plain_bar(800) + plain_bar(1100))[1] == 0
print("PASS: missed barline")


# ---- Tenor and bass on one staff: two layers in one bar, chords in the next. The split is
# made bar by bar, so the bass isn't left with rests wherever homr read chords.
def sn(measure, onset, midi, layer, dur=4):
    return SourceNote(ET.Element("note"), measure, onset, dur, midi, layer, False)


notes = [
    # bar 0: chords in one layer (tenor above bass)
    sn(0, 0, 62, "5"), sn(0, 0, 50, "5"), sn(0, 4, 64, "5"), sn(0, 4, 52, "5"),
    # bar 1: two layers, stems up (tenor) and down (bass)
    sn(1, 0, 62, "5", 8), sn(1, 0, 55, "6", 8),
]
tenor, bass = _choose_lines(notes, 2)
assert [(n.measure, n.midi) for n in tenor] == [(0, 62), (0, 64), (1, 62)], tenor
assert [(n.measure, n.midi) for n in bass] == [(0, 50), (0, 52), (1, 55)], bass

# Unison: homr gives the bass layer only from its second shared notehead on
notes = [sn(0, 0, 50, "5"), sn(0, 4, 50, "5"), sn(0, 8, 50, "5"), sn(0, 4, 50, "6"), sn(0, 8, 50, "6"),
         sn(1, 0, 60, "5"), sn(1, 0, 48, "6")]
tenor, bass = _choose_lines(notes, 2)
assert [(n.measure, n.onset) for n in bass] == [(0, 4), (0, 8), (0, 0), (1, 0)], [(n.measure, n.onset) for n in bass]
# A bass that sings other notes still shares the first notehead (no rest printed there;
# Bach chorales, 2026-12-08: see voices._shared_gaps)
notes = [sn(0, 0, 50, "5"), sn(0, 4, 50, "5"), sn(0, 4, 45, "6"), sn(1, 0, 60, "5"), sn(1, 0, 48, "6")]
tenor, bass = _choose_lines(notes, 2)
assert [(n.measure, n.onset, n.midi) for n in bass] == [(0, 4, 45), (0, 0, 50), (1, 0, 48)], bass
# ...but a bass that rests first is left as read
rest_first = SourceNote(ET.Element("note"), 0, 0, 4, None, "6", False)
notes = [sn(0, 0, 50, "5"), sn(0, 4, 50, "5"), rest_first, sn(0, 4, 45, "6"), sn(1, 0, 60, "5"), sn(1, 0, 48, "6")]
tenor, bass = _choose_lines(notes, 2)
assert [(n.measure, n.onset) for n in bass if n.midi is not None] == [(0, 4), (1, 0)], bass
print("PASS: two singers on one staff, bar by bar")


# ---- Let It Snow's pickup: homr wrote one note of the tenor/bass chord as a soprano note,
# though the upper staff only has a quarter rest. It goes back to the lower staff.
from choirscan import strays  # noqa: E402


def rest(kern, position, x, y):
    s = EncodedSymbol(f"rest_{kern}", "_", "_", "_", "_", position)
    s.image_coordinates = (float(x), float(y))
    return s


pickup = bar([rest(4, "upper", 264, 333), note("8.", "D4", "lower", 260, 491), note("8.", "D3", "lower", 260, 555)],
             [note(16, "C4", "upper", 326, 378), note(16, "C3", "lower", 311, 539)])
symbols = pickup + plain_bar(400)
fixed, n = strays.move_strays(symbols)
assert n == 1, n
assert [s.pitch for s in fixed if s.rhythm.startswith("note") and s.position == "upper"] == []
# A soprano who really sings with the tenors (her bar adds up without them) keeps her note
sung = bar([note(4, "G4", "upper", 264, 333), note(4, "D3", "lower", 260, 555)])
assert strays.move_strays(sung + plain_bar(400))[1] == 0
print("PASS: stray note moved back to its staff")

# ---- Bar numbers: a pickup is bar 0; a number printed at the start of a line wins
from types import SimpleNamespace  # noqa: E402
from choirscan import numbering  # noqa: E402


def score_xml(first_len, beats=4):
    m = lambda n, d: (f'<measure number="{n}"><attributes><divisions>1</divisions><time><beats>{beats}</beats>'  # noqa: E731
                      f"<beat-type>4</beat-type></time></attributes><note><rest/><duration>{d}</duration></note></measure>")
    return ET.fromstring(f'<score-partwise><part id="P1">{m(1, first_len)}{m(2, 4)}{m(3, 4)}</part></score-partwise>')


box = lambda system, top: SimpleNamespace(system=system, top=top, bottom=top + 80, left=100, right=1500, staves=1)  # noqa: E731
rec = SimpleNamespace(system_starts=[0, 5, 10], staffs=[box(0, 200), box(1, 700), box(2, 1200)])
sc = score_xml(1)
assert numbering.number_bars(sc, rec, []) == 0
assert [m.get("number") for m in sc.iter("measure")] == ["0", "1", "2"] and sc.find(".//measure").get("implicit") == "yes"
assert numbering.number_bars(score_xml(4), rec, []) == 1
# "5" over the second line, whose first bar is bar 5 of the reading: bar 0 is printed 0
five = {"text": "5", "left": 96, "top": 650, "right": 118, "bottom": 690}
assert numbering.number_bars(score_xml(4), rec, [five]) == 0
# Highlighted from the middle of a piece (no time signature printed there): "21" over the second
# line makes the first bar 16
def middle():
    m = score_xml(4)
    for t in m.iter("time"):
        t.set("guessed", "yes")
    return m


assert numbering.number_bars(middle(), rec, [dict(five, text="21")]) == 16
# ... but a reading that starts the piece starts at bar 1: "41" over its second line is a "4a" label
# (the repeat of bar 4) misread, which showed Nun ruhen as bars 36-49
assert numbering.number_bars(score_xml(4), rec, [dict(five, text="41")]) == 1
# ... and a number giving a negative start ("8a" read as "8" past bar 10) is skipped for a later line's
nine = {"text": "15", "left": 96, "top": 1150, "right": 118, "bottom": 1190}
assert numbering.number_bars(middle(), rec, [dict(five, text="3"), nine]) == 5
# A pickup that opens the piece is bar 0 even when a misread barline makes the printed numbers say 1
assert numbering.number_bars(score_xml(1), rec, [dict(five, text="6")]) == 0
# A number far from the start of a line (a page number, a fingering) is no bar number
assert numbering.number_bars(score_xml(4), rec, [dict(five, left=1400, right=1430)]) == 1
# A hymnal's song number beside its title, or above "Refrain", is no bar number
song = {"text": "313", "left": 96, "top": 110, "right": 170, "bottom": 150}
title = [{"text": "ALLELUIA", "left": 700, "top": 112, "right": 860, "bottom": 148},
         {"text": "NO.", "left": 875, "top": 112, "right": 950, "bottom": 148}]
assert numbering.number_bars(score_xml(4), rec, [song] + title) == 1
refrain = {"text": "Refrain", "left": 98, "top": 158, "right": 200, "bottom": 190}
assert numbering.number_bars(score_xml(4), rec, [song, refrain]) == 1
# ... but a bar number with a tempo word beside it, near the start of the line, still counts
assert numbering.number_bars(score_xml(4), rec, [five, {"text": "rit.", "left": 160, "top": 650, "right": 220, "bottom": 690}]) == 0
# A photographed hymnal: "242 SING OF MARY", the title right after the number, over the left end
# of the first staff (Kevin's phone showed "Bar 242")
hymn = {"text": "242", "left": 96, "top": 140, "right": 150, "bottom": 172}
small_caps = [{"text": "SING", "left": 160, "top": 140, "right": 230, "bottom": 172},
              {"text": "OF", "left": 240, "top": 148, "right": 270, "bottom": 172},
              {"text": "MARY", "left": 280, "top": 140, "right": 360, "bottom": 172}]
assert numbering.number_bars(score_xml(4), rec, [hymn] + small_caps) == 1
# ... and with only the number read, it can't be bar 242 over the line that starts the piece
assert numbering.number_bars(score_xml(4), rec, [hymn]) == 1
# (a section from the middle has no printed time signature there: its number counts)
mid = score_xml(4)
for t in mid.iter("time"):
    t.set("guessed", "yes")
assert numbering.number_bars(mid, rec, [dict(hymn, text="21")]) == 21
# A tempo word right after a bar number is no title
assert numbering.number_bars(score_xml(4), rec, [five, {"text": "Allegro", "left": 130, "top": 650, "right": 260, "bottom": 690}]) == 0
print("PASS: bar numbers")

# ---- Ties: the model marks the tie on one notehead of a chord; both voices hold
from homr.music_xml_generator import tie_event  # noqa: E402


def xnote(step, octave, slur=None, chord=False):
    n = ET.fromstring(f"<note>{'<chord/>' if chord else ''}<pitch><step>{step}</step><octave>{octave}</octave></pitch>"
                      f"<duration>1</duration><voice>1</voice><staff>1</staff></note>")
    if slur:
        ET.SubElement(ET.SubElement(n, "notations"), "slur", type=slur)
    return n


before = [xnote("B", 4, "start"), xnote("G", 4, chord=True)]
after = [xnote("B", 4, "stop"), xnote("G", 4, chord=True)]
tie_event(before, after)
assert [[t.get("type") for t in n.findall("tie")] for n in before + after] == [["start"], ["start"], ["stop"], ["stop"]]
# Without a tie in the chord (a slur to another pitch), nothing is tied
before = [xnote("B", 4, "start"), xnote("G", 4, chord=True)]
after = [xnote("C", 5, "stop"), xnote("G", 4, chord=True)]
tie_event(before, after)
assert not any(n.findall("tie") for n in before + after)
print("PASS: chord ties")

# A sixteenth with its syllable, held over the beat into a note without one: "fright - ful__"
from choirscan.ties import tie_unsung  # noqa: E402


def sung(step, dur, typ, lyric=None):
    ly = f"<lyric><text>{lyric}</text></lyric>" if lyric else ""
    return f"<note><pitch><step>{step}</step><octave>4</octave></pitch><duration>{dur}</duration><type>{typ}</type>{ly}</note>"


part = ('<score-partwise><part id="P1"><measure number="1"><attributes><divisions>4</divisions></attributes>'
        + sung("G", 3, "eighth", "fright")
        + sung("D", 1, "16th", "ful") + sung("D", 4, "quarter") + sung("E", 4, "quarter", "but") + sung("E", 4, "quarter", "the")
        + "</measure></part></score-partwise>")
sc = ET.fromstring(part)
assert tie_unsung(sc) == 1
assert [[t.get("type") for t in n.findall("tie")] for n in sc.iter("note")] == [[], ["start"], ["stop"], [], []]
# A repeated note with its own syllable is sung again
sc = ET.fromstring(part.replace(sung("D", 4, "quarter"), sung("D", 4, "quarter", "so")))
assert tie_unsung(sc) == 0
print("PASS: ties from the words")
