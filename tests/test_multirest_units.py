"""Multi-measure rests counted from their printed number, and bars split over a line break
(choirscan.multirest), on hand-built homr tokens shaped like Pietà's (Glory & Praise):
an opening "6" bar rest that homr read as 10, a "3" it read as 5 chorded with a rest on the
other staff, and a verse bar of three beats ending one line, its last beat starting the next."""
import os, sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
from choirscan import compat  # noqa: F401,E402
from homr.transformer.vocabulary import EncodedSymbol  # noqa: E402
from choirscan import multirest, pipeline  # noqa: E402


def sym(rhythm, pitch="_", position="upper", x=None):
    s = EncodedSymbol(rhythm, pitch, "_", "_", "_", position)
    if x is not None:
        s.image_coordinates = (float(x), 400.0)
    return s


def start():
    return [sym("clef_G2", x=250), sym("keySignature_-3", x=300), sym("timeSignature/4", x=350)]


def word(text, left, top, right, bottom):
    return {"text": text, "left": left, "top": top, "right": right, "bottom": bottom}


def bars_of(symbols):
    return pipeline._measures_by_system(symbols)


failures = []


def check(name, got, want):
    if got != want:
        failures.append(f"{name}: got {got!r}, want {want!r}")
    print(("ok  " if got == want else "FAIL") + f" {name}")


# 1. A "6" printed over a multi-rest homr read as 10 bars
staff = start() + [sym("rest_10m", x=480), sym("barline", x=628), sym("note_2", "C5", x=674), sym("note_2", "B4", x=742), sym("barline", x=812)]
words = [word("6", 494, 297, 511, 322), word("301", 233, 139, 308, 175)]
fixed, n = multirest.fix_counts(staff, 329, 230, 1470, words)
check("printed 6 wins over homr's 10", [s.rhythm for s in fixed if s.rhythm.startswith("rest")], ["rest_6m"])
check("one bar changed", n, 1)
check("bars counted with the multi-rest", bars_of(fixed), [7])

# 2. A "3" over a multi-rest homr chorded with a rest on the lower staff of a grand staff
staff = start() + [sym("rest_5m", x=439), sym("chord"), sym("rest_8", position="lower", x=472), sym("barline", x=567),
                   sym("rest_2", x=624), sym("rest_4", x=687), sym("note_4", "B4", x=744), sym("barline", x=780)]
words = [word("3", 453, 1392, 467, 1416), word("8", 1010, 1452, 1043, 1482)]
fixed, n = multirest.fix_counts(staff, 1421, 230, 1461, words)
check("chorded multi-rest becomes one rest_3m", [s.rhythm for s in fixed][3:5], ["rest_3m", "barline"])
check("bars: 3 + 1", bars_of(fixed), [4])

# 3. No number over a plain bar of rest: left alone; a number inside the staff (a chord read as "8") ignored
staff = start() + [sym("rest_1", x=500), sym("barline", x=600)]
fixed, n = multirest.fix_counts(staff, 1421, 230, 1461, [word("8", 480, 1452, 520, 1482)])
check("plain bar rest kept", ([s.rhythm for s in fixed], n), ([s.rhythm for s in staff], 0))

# 3b. Lamb of God (Haugen): homr read the thick bar under a printed "2" as notes far below the
# staff, all of them unsure; the bar is the multi-rest. A bar of sure notes under a number stays.
def unsure(rhythm, pitch="_", x=None, conf=0.3):
    s = sym(rhythm, pitch, x=x)
    s.confidence = conf
    return s

staff = start() + [unsure("note_2.", "D2", x=1662), sym("chord"), unsure("note_16", "E2", x=1976), sym("barline", x=2108)]
fixed, n = multirest.fix_counts(staff, 1268, 70, 2117, [word("2", 1830, 1227, 1858, 1265)])
check("unsure notes under a 2 become rest_2m", [s.rhythm for s in fixed][3:], ["rest_2m", "barline"])
staff = start() + [unsure("note_2.", "D4", x=1662, conf=0.9), sym("barline", x=2108)]
fixed, n = multirest.fix_counts(staff, 1268, 70, 2117, [word("2", 1830, 1227, 1858, 1265)])
check("sure notes under a 2 kept", ([s.rhythm for s in fixed], n), ([s.rhythm for s in staff], 0))

# 3c. Joseph's Carol (Kevin's phone, 2026-12-11): the solo staff rests in its first bar under
# "Andante tranquillo ♩ = 63", and a later line starts with a bar of rest under the bar number
# "106" printed over the clef. Neither number is a rest count.
staff = start() + [sym("rest_2", x=600), sym("barline", x=800), sym("note_4", "C4", x=850), sym("barline", x=1000)]
tempo = [word("Andante", 307, 391, 422, 422), word("tranquillo", 434, 391, 578, 422),
         word("=", 604, 391, 620, 422), word("63", 632, 391, 662, 422)]
fixed, n = multirest.fix_counts(staff, 465, 190, 1465, tempo)
check("metronome speed over a bar of rest is not a count", ([s.rhythm for s in fixed], n), ([s.rhythm for s in staff], 0))
fixed, n = multirest.fix_counts(staff, 465, 190, 1465, [word("c.", 590, 391, 616, 422), word("63", 632, 391, 662, 422)])
check("'c. 63' is not a count either", n, 0)
staff = [sym("clef_G2", x=110), sym("keySignature_-3", x=170), sym("rest_2", x=600), sym("barline", x=800)]
fixed, n = multirest.fix_counts(staff, 19503, 83, 1490, [word("106", 86, 19457, 131, 19477)])
check("bar number over the clef is not a count", ([s.rhythm for s in fixed], n), ([s.rhythm for s in staff], 0))
fixed, n = multirest.fix_counts(staff, 19503, 83, 1490, [word("106", 86, 19457, 131, 19477), word("4", 590, 19470, 610, 19495)])
check("a count over the bar itself still counts", [s.rhythm for s in fixed][2], "rest_4m")

# 4. A staff not printed in a system keeps step with a multi-rest
shown = start() + [sym("rest_6m", x=480), sym("barline"), sym("note_1", "C5"), sym("barline")]
rests = multirest.rests_like(shown, False)
# homr gives the hidden staff the shown staff's key and time signature first
check("hidden staff gets the multi-rest", [s.rhythm for s in rests],
      ["keySignature_-3", "timeSignature/4", "rest_6m", "barline", "measureRest", "barline"])


# 5. A bar split over a line break: 3 beats end line 1, 1 beat starts line 2, in two parts
def line(*bars, first=True):
    out = start() if first else [sym("clef_G2"), sym("keySignature_-3")]
    for b in bars:
        out += [sym(r, p) for r, p in b] + [sym("barline")]
    return out + [sym("newline")]


full = [("note_1", "C5")]
sop = line(full, [("note_2.", "B4")]) + line([("note_4", "B4")], full, first=False)
alt = line(full, [("note_2.", "G4")]) + line([("note_4", "G4")], full, first=False)
voices = [list(sop), list(alt)]
check("one line break joined", multirest.join_split_bars(voices), 1)
check("bars per line after joining (the joined bar counts on the second)", bars_of(voices[0]), [1, 2])
onsets = [(sy, m, str(t)) for _, sy, m, t in pipeline._bars_and_onsets(voices[0])]
check("onsets go on across the break", onsets, [(0, 0, "0"), (0, 1, "0"), (1, 1, "3/4"), (1, 2, "0")])
xml = pipeline._generate_xml(voices)
measures = xml.find("part").findall("measure")
check("MusicXML has 3 bars", len(measures), 3)

# 6. Not joined when the two halves don't make a bar, or one part has a full bar there
sop = line(full, [("note_2", "B4")]) + line([("note_4", "B4")], full, first=False)
check("2 + 1 beats: not joined", multirest.join_split_bars([sop]), 0)
sop = line(full, [("note_2.", "B4")]) + line([("note_4", "B4")], full, first=False)
alt = line(full, full) + line(full, full, first=False)
check("another part has whole bars: not joined", multirest.join_split_bars([sop, alt]), 0)

# 7. A resting part (bar rests) goes along with the join
sop = line(full, [("note_2.", "B4")]) + line([("note_4", "B4")], full, first=False)
rest = line(full, [("measureRest", "_")]) + line([("measureRest", "_")], full, first=False)
voices = [sop, rest]
check("joined with a resting part", multirest.join_split_bars(voices), 1)
check("resting part keeps step", bars_of(voices[1]), bars_of(voices[0]))

if failures:
    print("\n".join(failures))
    sys.exit(1)
print("multirest: all passed")
