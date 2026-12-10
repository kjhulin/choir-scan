"""Key signatures misread at the start of a line of music (choirscan.keys).

Bach "bwv110.7" (tests/data/choral): homr read two sharps on the first line and one on the
others, so every C# after the first line came out as C, in bars that looked fine.
"""
import os, sys
import xml.etree.ElementTree as ET
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
from choirscan import keys  # noqa: E402


def bar(notes, key=None, new_line=False, right_bar=None):
    """notes: 'C', 'C#', 'Cn' (natural sign read)."""
    m = ET.Element("measure")
    if new_line:
        ET.SubElement(m, "print", {"new-system": "yes"})
    if key is not None:
        ET.SubElement(ET.SubElement(ET.SubElement(m, "attributes"), "key"), "fifths").text = str(key)
    for n in notes:
        p = ET.SubElement(ET.SubElement(m, "note"), "pitch")
        ET.SubElement(p, "step").text = n[0]
        if n[1:] == "#":
            ET.SubElement(p, "alter").text = "1"
        elif n[1:] == "n":
            ET.SubElement(p, "alter").text = "0"
        ET.SubElement(p, "octave").text = "5"
    if right_bar:
        b = ET.SubElement(m, "barline", {"location": "right"})
        ET.SubElement(b, "bar-style").text = right_bar
    return m


def score(*bars):
    s = ET.Element("score-partwise")
    p = ET.SubElement(s, "part", {"id": "P1"})
    p.extend(bars)
    return s


def spelled(s):
    return [[n.findtext("pitch/step") + {"1": "#", "0": "n", None: ""}[n.findtext("pitch/alter")] for n in m.iter("note")]
            for m in s.iter("measure")]


def check(name, got, want):
    print(("ok   " if got == want else "FAIL ") + name + ("" if got == want else f": got {got}, want {want}"))
    if got != want:
        sys.exit(1)


# D major; the second and third lines read with one sharp: their Cs get the sharp back
s = score(bar(["F#", "C#"], key=2), bar(["C#", "D"]), bar(["F#", "C"], key=1, new_line=True), bar(["C", "Cn"]),
          bar(["C"], new_line=True))
keys.steady(s)
check("misread line keeps the key", spelled(s), [["F#", "C#"], ["C#", "D"], ["F#", "C#"], ["C#", "Cn"], ["C#"]])
check("key element corrected", [k.text for k in s.iter("fifths")], ["2", "2"])

# After a double barline the new key is real
s = score(bar(["F#", "C#"], key=2), bar(["C#"], right_bar="light-light"), bar(["F#", "C"], key=1, new_line=True),
          bar(["C"]))
keys.steady(s)
check("key change after a double bar kept", spelled(s), [["F#", "C#"], ["C#"], ["F#", "C"], ["C"]])

# A key change in the middle of a line is printed music, not a misread
s = score(bar(["C#"], key=2), bar(["C"], key=1), bar(["C"]))
keys.steady(s)
check("key change mid-line kept", spelled(s), [["C#"], ["C"], ["C"]])

# The first line misread with one sharp too few: the lines with the sharp win
s = score(bar(["C"], key=1), bar(["C#"], key=2, new_line=True), bar(["C#"]), bar(["C#"], new_line=True))
keys.steady(s)
check("the lost sharp comes back on the first line", spelled(s), [["C#"], ["C#"], ["C#"], ["C#"]])
# A line read with no key signature at all, in a flat key: the flats win
s = score(bar(["B"], key=-1), bar(["B"], key=0, new_line=True), bar(["B"]), bar(["B"], new_line=True))
keys.steady(s)
check("flat key kept", [k.text for k in s.iter("fifths")], ["-1", "-1"])
check("Bs get the flat", [n.findtext("pitch/alter") for n in s.iter("note")][1:], ["-1", "-1", "-1"])
print("all ok")
