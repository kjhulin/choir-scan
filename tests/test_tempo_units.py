"""Small checks of reading printed tempo marks from OCR words, no models needed."""
import os, sys
import xml.etree.ElementTree as ET
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
from choirscan import compat  # noqa: F401,E402
from choirscan.tempo import Word, _phrases, read_phrase, carry_into, tempo_of  # noqa: E402


def phrase(text, y=100, x0=100):
    out, x = [], x0
    for i, t in enumerate(text.split()):
        out.append(Word(i, t, x, y, x + 12 * len(t), y + 24)); x += 12 * len(t) + 10
    return out


def q(text, beats=4, beat_type=4):
    m = read_phrase(phrase(text), beats, beat_type)
    return None if m is None else round(m.quarters, 2)


# Metronome marks as ML Kit reads them: the note sign comes out as J, •, d or nothing
assert q("Andante tranquillo • = 63") == 63
assert q("Andante tranquillo J = 63") == 63
assert q("♩ = 96") == 96
assert q("q = 120") == 120
assert q("J=72") == 72
assert q("(♩ = c. 88)") == 88
assert q("= 100") == 100
assert q("M.M. 108") == 108
assert q("♩. = 60") == 90          # dotted quarter
assert q("J = 60", 6, 8) == 90      # unclear sign in 6/8: a dotted quarter
assert q("d = 60", 2, 2) == 120     # half note in cut time
assert q("(d = 63-69)", 3, 4) == 63  # Lamb of God (Haugen): ML Kit reads a quarter note as "d" too
assert q("J = 60", 2, 2) == 120
assert q("♩ = 60", 2, 2) == 60      # a clear quarter sign wins over the time signature
assert q("♪ = 132", 3, 8) == 66
m = read_phrase(phrase("Andante tranquillo J = 63"))
assert m.term == "Andante tranquillo" and m.unit == "quarter" and m.per_minute == 63, m

# Tempo words alone
assert q("Andante") == 80
assert q("Allegro moderato") == 116
assert q("Allegro") == 132
assert q("Allegro", 6, 8) == 148.5
assert q("Slowly") == 63
assert q("slowly") is None                       # lower case English: a lyric
assert q("Slowly the night is fall ing") is None  # a lyric line
assert q("Ding, dong, ding, dong,") is None
assert read_phrase(phrase("rit.")).kind == "rit"
assert q("15 Bb") is None and q("Order #4249971.") is None
print("PASS: tempo phrases")

# Phrases: words on one line, split at big gaps
ws = phrase("Andante J = 63") + phrase("Long and wea-ry", y=300) + phrase("mp", x0=1500)
got = [[w.text for w in p] for p in _phrases(ws)]
assert ["Andante", "J", "=", "63"] in got and ["mp"] in got, got
print("PASS: tempo phrase grouping")

# Trimming keeps the tempo in force at the first kept bar
score = ET.fromstring(
    "<part><measure><attributes/><direction><sound tempo='63'/></direction><note/></measure>"
    "<measure><note/></measure><measure><direction><sound tempo='90'/></direction><note/></measure></part>"
)
ms = score.findall("measure")
carry_into(ms, 1)
assert [tempo_of(e) for e in ms[1] if e.tag == "direction"] == [63.0]
carry_into(ms, 2)
assert [tempo_of(e) for e in ms[2] if e.tag == "direction"] == [90.0]
print("PASS: tempo carried into trimmed sections")

# Marks are placed over the staff below them, at the bar they start at
from fractions import Fraction  # noqa: E402
from choirscan.pipeline import NoteAnchor, Recognition, Span, StaffBox  # noqa: E402
from choirscan.tempo import find  # noqa: E402

rec = Recognition(xml=ET.Element("score-partwise"))
rec.staffs = [StaffBox(0, 200, 260, 100, 1900, 1, 0, 0), StaffBox(1, 600, 660, 100, 1900, 1, 0, 0)]
rec.spans = [{0: Span(0, 4)}, {0: Span(4, 4)}]
for s, top in ((0, 200), (1, 600)):
    for k, x in enumerate((500, 850, 1200, 1550)):  # bar k starts with a note at x
        rec.anchors.append(NoteAnchor(0, "upper", s, 4 * s + k, Fraction(0), x, top + 30))
w = lambda t, x, y: {"text": t, "left": x, "top": y, "right": x + 12 * len(t), "bottom": y + 24}  # noqa: E731
words = [w("Andante", 120, 160), w("J", 220, 160), w("=", 240, 160), w("72", 260, 160)]     # above system 1
words += [w("Hark", 500, 290), w("how", 600, 290)]                                            # lyrics of system 1
words += [w("Allegro", 1150, 560)]                                                           # over bar 7 of system 2
words += [w("Slowly", 500, 400)]                                                             # nearer the staff above
got = [(m.bar, m.quarters) for m in find(rec, words)]
assert got == [(0, 72.0), (6, 132)], got
print("PASS: tempo marks placed at their bars")

# Changes of speed without a number
def kind(text):
    m = read_phrase(phrase(text))
    return None if m is None else (m.kind, m.term)

assert kind("rit.") == ("rit", "rit.")
assert kind("rall") == ("rit", "rall.")
assert kind("rall poco a poco") == ("rit", "rall.")
assert kind("poco rit.") == ("rit", "poco rit.")
assert kind("molto rallentando") == ("rit", "molto rallentando")
assert kind("accel.") == ("accel", "accel.")
assert kind("a tempo") == ("atempo", "a tempo")
assert kind("Tempo I") == ("primo", "Tempo I")
assert kind("Meno mosso") == ("slower", "Meno mosso")
assert kind("Più mosso") == ("faster", "Più mosso")
assert kind("tempo") is None and kind("a") is None
assert kind("rit. Ding, dong, ding, dong. To the bells they ring") is None
print("PASS: tempo changes")

# rit. over the third note of bar 2 is placed at that note
words2 = [w("rit.", 1100, 560)]
rec.anchors.append(NoteAnchor(0, "upper", 1, 5, Fraction(1, 4), 960, 630))
rec.anchors.append(NoteAnchor(0, "upper", 1, 5, Fraction(1, 2), 1110, 630))
got = [(m.bar, m.kind, m.onset) for m in find(rec, words2)]
assert got == [(5, "rit", 2.0)], got
from choirscan.tempo import write  # noqa: E402
sc = ET.fromstring(
    "<score-partwise><part>" + "<measure><attributes><divisions>2</divisions></attributes></measure>" * 5
    + "<measure>" + "<note><duration>2</duration></note>" * 4 + "</measure></part></score-partwise>"
)
write(sc, find(rec, words2))
assert [c.tag for c in sc.findall("part/measure")[5]] == ["note", "note", "direction", "note", "note"]
assert sc.find(".//direction/sound") is None and sc.findtext(".//direction//words") == "rit."
print("PASS: rit. placed at its note")
assert kind("40 rit.") == ("rit", "rit.") and q("12 Allegro") == 132
print("PASS: bar numbers before a mark")
