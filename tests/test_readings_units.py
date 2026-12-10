"""Whole-bar readings for "Check bars" (choirscan.readings), on small hand-made hymn bars.

Each case is a wrong bar seen in the Bach chorale set (tests/data/choral), reduced to one bar:
the right reading must be among the choices the phone shows (the best three).
"""
import os, sys
import xml.etree.ElementTree as ET
from fractions import Fraction
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
from choirscan import readings as rd  # noqa: E402

failures = []
DIV = 2


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else ": " + detail))
    if not ok:
        failures.append(name)


def bar(spec, fifths=0, target=Fraction(4)):
    """spec: 'C4/1 r/1 D#4/2' (pitch or r, slash, quarters)."""
    m = ET.Element("measure")
    for tok in spec.split():
        p, length = tok.split("/")
        n = ET.SubElement(m, "note")
        if p == "r":
            ET.SubElement(n, "rest")
        else:
            pe = ET.SubElement(n, "pitch")
            ET.SubElement(pe, "step").text = p[0]
            alter = p.count("#") - p.count("b")
            if alter:
                ET.SubElement(pe, "alter").text = str(alter)
            ET.SubElement(pe, "octave").text = p[-1]
        ET.SubElement(n, "duration").text = str(int(Fraction(length) * DIV))
        ET.SubElement(n, "voice").text = "1"
    return rd.parse_bar(m, DIV, fifths, target)


def fmt(measure):
    b = rd.parse_bar(measure, DIV, 0, Fraction(4))
    out = []
    for e in b.events:
        if e.sounding:
            p = e.notes[0].find("pitch")
            alter = int(p.findtext("alter", "0"))
            name = p.findtext("step") + ("#" * alter if alter > 0 else "b" * -alter) + p.findtext("octave")
        else:
            name = "r"
        out.append(f"{name}/{e.length}")
    return " ".join(out)


def choices(b, others, fifths=0, partners=None):
    base, out = rd.readings(b, others, fifths, partners)
    return base, [(s, fmt(m)) for s, _, m in out]


def offered(name, b, others, want, fifths=0, partners=None, top=3):
    base, got = choices(b, others, fifths, partners)
    seen = []
    for _, f in got:
        if f not in seen:
            seen.append(f)
    check(name, want in seen[:top], f"want {want}, got {seen[:top]}")
    return base, got


# Shared notehead given to the other voice: tenor has a rest where it sings the bass's C
soprano = bar("E5/1 D5/1 C5/1 D5/1")
alto = bar("G4/1 G4/1 G4/1 G4/1")
bass = bar("C3/1 G3/1 E3/1 G3/1")
tenor = bar("r/1 B3/1 C4/1 B3/1")
bass_shared = bar("C4/1 G3/1 E3/1 G3/1")
offered("shared note filled from the voice on the same staff", tenor, [soprano, alto, bass_shared],
        "C4/1 B3/1 C4/1 B3/1", partners=[bass_shared])

# Notes read too short: halves read as quarters with rests after them
alto_short = bar("G4/1 r/1 F4/1 r/1")
halves = bar("C5/2 D5/2")
offered("notes held to the next note", alto_short, [halves, bar("C3/2 B2/2"), bar("E4/2 F4/2")], "G4/2 F4/2")

# Lost key-signature sharp (D major read as C on a later system)
alto_flat = bar("F4/1 E4/1 D4/1 C4/1", fifths=2)
offered("notes as the key signature says", alto_flat,
        [bar("A4/1 G4/1 F#4/1 E4/1", 2), bar("D4/1 C#4/1 B3/1 A3/1", 2), bar("D3/1 A2/1 B2/1 F#2/1", 2)],
        "F#4/1 E4/1 D4/1 C#4/1", fifths=2)

# Nothing to fix: a right bar gets no reading that scores higher than it
base, got = choices(bar("E5/1 D5/1 C5/1 D5/1"), [alto, bass, bar("C4/1 B3/1 C4/1 B3/1")])
check("a right bar keeps its own reading on top", all(s <= base for s, _ in got),
      f"base {base}, best {got[:1]}")

# A reading is always a whole bar
_, got = choices(tenor, [soprano, alto, bass_shared], partners=[bass_shared])
check("every reading fills the bar", all(sum(Fraction(t.split('/')[1]) for t in f.split()) == 4 for _, f in got),
      str([f for _, f in got]))

if failures:
    print(f"{len(failures)} failed")
    sys.exit(1)
print("all ok")
