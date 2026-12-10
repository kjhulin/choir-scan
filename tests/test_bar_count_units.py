"""homr's MusicXML and the pipeline count the same bars.

A system that opens with a barline or a start-repeat right after its clef, key and time
(a hymn page photographed from a carol book, 2026-12-08) made homr write an empty first bar.
The pipeline counts only bars with music, so every bar of the score came out one bar late:
the scan's note markers then sat one bar off from the notes they belong to.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
from choirscan.pipeline import _bars_and_onsets, _measures_by_system  # noqa: E402  (first: sets up homr)
from homr.music_xml_generator import XmlGeneratorArguments, generate_xml  # noqa: E402
from homr.transformer.vocabulary import EncodedSymbol, empty  # noqa: E402


def S(r, p="."):
    note = r.startswith("note")
    return EncodedSymbol(r, p, lift=empty if note else ".", articulation=empty if note else ".", slur=empty if note else ".", position="upper" if r.startswith(("note", "rest", "clef")) else ".")


def bar(pitch):
    return [S("note_4", pitch) for _ in range(4)]


def opening(*after):
    return [S("clef_G2"), S("keySignature_-2"), S("timeSignature/4"), *[S(a) for a in after]]


def check(name, symbols, expected_bars):
    xml = generate_xml(XmlGeneratorArguments(False, None, None), [symbols], "")
    measures = xml.find("part").findall("measure")
    firsts = [m.find("note/pitch/step").text + m.find("note/pitch/octave").text for m in measures]
    assert firsts == expected_bars, (name, firsts)
    assert sum(_measures_by_system(symbols)) == len(measures), (name, _measures_by_system(symbols))
    # Every note the pipeline places is in the XML bar it says
    for sym, _, m, _ in _bars_and_onsets(symbols):
        steps = {n.find("pitch/step").text + n.find("pitch/octave").text for n in measures[m].findall("note")}
        assert sym.pitch in steps, (name, sym.pitch, m)
    return measures


# Start-repeat straight after the time signature, as homr read Ding Dong Merrily
ms = check("repeat at start", opening("repeatStart") + bar("C5") + [S("barline")] + bar("D5") + [S("barline"), S("newline")]
           + [S("clef_G2"), S("keySignature_-2")] + bar("E5") + [S("repeatEnd")] + bar("F5") + [S("barline"), S("newline")],
           ["C5", "D5", "E5", "F5"])
assert ms[0].find("attributes/time") is not None and ms[0].find("attributes/clef") is not None
# The system's opening barline read as a barline, then the next system the same way
check("barline at start", opening("barline") + bar("C5") + [S("barline"), S("newline"), S("clef_G2"), S("barline")]
      + bar("D5") + [S("barline")], ["C5", "D5"])
# A double bar read as a barline and an end-repeat: one bar, and it keeps its repeat
ms = check("barline then end-repeat", opening() + bar("C5") + [S("barline"), S("repeatEnd")] + bar("D5") + [S("barline")],
           ["C5", "D5"])
assert ms[0].find("barline/repeat") is not None
# A start-repeat between bars still opens the next bar
check("repeat between bars", opening() + bar("C5") + [S("repeatEndStart")] + bar("D5") + [S("barline")], ["C5", "D5"])
print("PASS: bar counts")
