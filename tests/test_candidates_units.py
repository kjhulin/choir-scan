"""Candidate readings of unsure bars (choirscan/candidates.py), no models needed."""
import os
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
from choirscan import candidates  # noqa: E402


@dataclass
class Anchor:  # the fields of choirscan.pipeline.NoteAnchor that candidates uses
    confidence: float
    alternatives: dict | None = None


def note(step, octave, dur, kind, alter=None, dots=0):
    a = f"<alter>{alter}</alter>" if alter is not None else ""
    d = "<dot/>" * dots
    return f"<note><pitch><step>{step}</step>{a}<octave>{octave}</octave></pitch><duration>{dur}</duration><type>{kind}</type>{d}</note>"


def score(*bars, fifths=0):
    attrs = f"<attributes><divisions>2</divisions><key><fifths>{fifths}</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time></attributes>"
    ms = "".join(f'<measure number="{i + 1}">{attrs if i == 0 else ""}{b}</measure>' for i, b in enumerate(bars))
    return ET.fromstring(f'<score-partwise><part id="P1">{ms}</part></score-partwise>')


full = note("C", 4, 8, "whole")
failed = 0


def check(name, cond):
    global failed
    print(("ok   " if cond else "FAIL ") + name)
    failed += not cond


# Bar 2: four quarters, the third unsure: homr's second guess is B (pitch), third a dotted quarter
s = score(full, note("C", 4, 2, "quarter") + note("D", 4, 2, "quarter") + note("A", 4, 2, "quarter") + note("C", 5, 2, "quarter"), full)
picks = {
    ("P1", 1, Fraction(0)): Anchor(0.95),
    ("P1", 1, Fraction(1, 2)): Anchor(
        0.55, {"rhythm": [("note_4", 0.7), ("note_4.", 0.2), ("note_8", 0.1)], "pitch": [("A4", 0.6), ("B4", 0.35), ("G4", 0.05)], "lift": [("_", 0.98), ("#", 0.01), ("b", 0.01)]}
    ),
}
out = candidates.build(s, picks, {})
check("one unsure bar", len(out["bars"]) == 1 and out["bars"][0]["measure"] == 1)
r = out["bars"][0]["readings"]
check("reading 0 is as read", r[0]["label"] == "As read" and "<step>A</step>" in r[0]["xml"])
check("second reading is B", len(r) >= 2 and r[1]["label"] == "note 3: B instead of A" and "<step>B</step>" in r[1]["xml"])
check("dotted quarter (bar too long) left out", all("dotted" not in x["label"] for x in r))
check("at most 3 readings", len(r) <= 3)

# A bar one eighth short: making the unsure quarter a dotted quarter fills it
s = score(full, note("C", 4, 2, "quarter") + note("D", 4, 2, "quarter") + note("E", 4, 2, "quarter") + note("F", 4, 1, "eighth"), full)
picks = {("P1", 1, Fraction(1, 4)): Anchor(0.5, {"rhythm": [("note_4", 0.6), ("note_4.", 0.35), ("note_2", 0.05)], "pitch": [("D4", 0.9), ("E4", 0.1)], "lift": [("_", 0.99)]})}
r = candidates.build(s, picks, {})["bars"][0]["readings"]
# (a whole-bar reading that holds the last note comes first; homr's own guess follows it)
dotted = [x for x in r if x["label"].startswith("note 2: dotted quarter note")]
check("dotted quarter offered when it fills the bar", len(dotted) == 1)
check("dotted xml has duration 3 and a dot", bool(dotted) and "<duration>3</duration><type>quarter</type><dot />" in dotted[0]["xml"])
check("whole-bar reading holds the short last note", any(x["label"] == "notes held to the next note" for x in r))
check("wrong-length pitch option left out", all("E instead" not in x["label"] for x in r))

# Key of G: a pitch move onto F gives F#; an accidental guess gives C#
s = score(full, note("G", 4, 4, "half") + note("A", 4, 4, "half"), full, fifths=1)
picks = {("P1", 1, Fraction(0)): Anchor(0.4, {"rhythm": [("note_2", 0.9)], "pitch": [("G4", 0.5), ("F4", 0.45)], "lift": [("_", 0.6), ("#", 0.4)]})}
r = candidates.build(s, picks, {})["bars"][0]["readings"]
labels = [x["label"] for x in r]
check("pitch move takes the key's sharp", "note 1: F♯ instead of G" in labels)
check("accidental guess", "note 1: G♯ instead of G" in labels)

# Score written an octave from homr's tokens (tenor): the move is relative
s = score(full, note("B", 3, 8, "whole"), full)
picks = {("P1", 1, Fraction(0)): Anchor(0.4, {"rhythm": [("note_1", 0.9)], "pitch": [("B4", 0.5), ("C5", 0.45)], "lift": [("_", 0.99)]})}
r = candidates.build(s, picks, {})["bars"][0]["readings"]
check("octave kept relative", len(r) == 2 and "<step>C</step><octave>4</octave>" in r[1]["xml"].replace("\n", "").replace(" ", ""))

# Box from positions
placed = {"staffs": [{"system": 0, "top": 10, "bottom": 50, "left": 5, "right": 500, "voices": ["P1"]}],
          "notes": {"P1": [{"measure": 0, "x": 50, "system": 0}, {"measure": 1, "x": 200, "system": 0}, {"measure": 2, "x": 350, "system": 0}]}}
b = candidates.build(s, picks, placed)["bars"][0]
check("box between neighbouring bars", b.get("box") == {"system": 0, "x0": 125.0, "x1": 275.0, "y0": 10, "y1": 50})

# The part of the page to show: barline to barline and the lyrics under the staff, even when
# a note of the bar was read into the next bar and a chord's stem runs through the staff
import numpy as np  # noqa: E402
from choirscan import snippet  # noqa: E402

page = np.full((400, 900), 255, np.uint8)
for top in (100, 300):  # this staff, and the next one down
    for k in range(5):
        page[top + 10 * k, 50:850] = 0
for x in (300, 600):  # barlines through this staff only
    page[100:141, x] = 0
page[80:150, 450] = 0  # a stem through the whole staff and past it
placed = {"staffs": [{"system": 0, "top": 100, "bottom": 140, "left": 50, "right": 850, "voices": ["P1"]},
                     {"system": 1, "top": 300, "bottom": 340, "left": 50, "right": 850, "voices": ["P1"]}],
          "notes": {"P1": [{"measure": 0, "x": 150, "y": 120, "system": 0},
                           {"measure": 1, "x": 350, "y": 120, "system": 0},
                           {"measure": 2, "x": 550, "y": 120, "system": 0},  # really the end of bar 1
                           {"measure": 2, "x": 700, "y": 120, "system": 0}]}}
v = snippet.view(page, placed, [n for n in placed["notes"]["P1"] if n["measure"] == 1], placed["staffs"][0])
check("view from barline to barline, past the stem", v is not None and 270 < v["x0"] < 300 and 600 < v["x1"] < 630)
check("view takes in the lyrics, not the next staff", v is not None and v["y0"] < 100 and 180 <= v["y1"] < 300)
check("box carries the view", "view" in candidates._box(placed, "P1", 1, page))
check("no image, no view", "view" not in candidates._box(placed, "P1", 1))
# A part with nothing placed in the bar: shown where its staff-mate's notes are
placed["staffs"][0]["voices"] = ["P1", "P2"]
placed["notes"]["P2"] = [{"measure": 1, "x": 360, "y": 125, "system": 0}]
placed["notes"]["P1"] = [n for n in placed["notes"]["P1"] if n["measure"] != 1]
b = candidates._box(placed, "P1", 1, page)
check("bar found from the staff-mate", b is not None and 270 < b["view"]["x0"] < 300 and 600 < b["view"]["x1"] < 630)
del placed["notes"]["P2"]
b = candidates._box(placed, "P1", 1, page)
check("bar found between the bars around it", b is not None and b["x0"] == 150 and b["x1"] == 550)

# Sure notes: nothing listed
check("sure bars not listed", candidates.build(s, {("P1", 1, Fraction(0)): Anchor(0.95)}, {})["bars"] == [])

if failed:
    sys.exit(1)
print("ALL CANDIDATE TESTS PASSED")
