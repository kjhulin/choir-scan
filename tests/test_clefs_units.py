"""A treble clef homr read as a C clef (choirscan.clefs).

Bach "bwv244.10" photo (tests/data/img): on the tilted, shaded second line homr read the alto's
treble clef as an alto (C) clef, so every alto note came out a seventh low.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
from homr.transformer.vocabulary import EncodedSymbol  # noqa: E402
from choirscan import clefs  # noqa: E402


def line(clef, notes, key=-4):
    out = [EncodedSymbol(clef), EncodedSymbol(f"keySignature_{key}")]
    for pitch, lift in notes:
        out.append(EncodedSymbol("note_4", pitch, lift))
    return out


# The same staff place in a treble clef is six steps up from an alto clef
s, changed = clefs.fix_first_clef(line("clef_C3", [("F3", "_"), ("D3", "b"), ("E3", "N")]), "treble")
assert changed and s[0].rhythm == "clef_G2"
got = [(x.pitch, x.lift) for x in s[2:]]
# (key Ab) F3 -> Eb4, flat by the key; Db3 (flat by the key) -> C4; E natural (a printed
# sign, a semitone above the key) -> D natural, a semitone above the key too
assert got == [("E4", "b"), ("C4", "_"), ("D4", "_")], got
print("C clef with a treble shape becomes treble, notes keep their staff place: OK")

# Only a C clef, and only when the shape is plainly treble
for clef, shape in (("clef_F4", "treble"), ("clef_C3", "bass"), ("clef_C3", ""), ("clef_G2", "treble")):
    s, changed = clefs.fix_first_clef(line(clef, [("F3", "_")]), shape)
    assert not changed and s[0].rhythm == clef and s[2].pitch == "F3", (clef, shape)
print("bass clefs, unsure shapes and real treble clefs are left alone: OK")

# A later clef ends the change
s, _ = clefs.fix_first_clef(line("clef_C3", [("F3", "_")]) + [EncodedSymbol("clef_F4"), EncodedSymbol("note_4", "F3", "_")], "treble")
assert s[2].pitch == "E4" and s[4].pitch == "F3"
print("notes after the next clef stay as read: OK")
