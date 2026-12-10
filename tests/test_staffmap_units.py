"""Checks of the first guess at who sings on each staff, no models needed."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
from choirscan.staffmap import guess  # noqa: E402

S, A, T, B = ["S"], ["A"], ["T"], ["B"]
assert guess([[1, 1, 1, 1]] * 2) == [[S, A, T, B]] * 2
# A solo staff above the choir in one system
assert guess([[1, 1, 1, 1], [1, 1, 1, 1, 1], [1, 1, 1, 1]])[1] == [["Solo"], S, A, T, B]
# Tenors and basses share a staff in one system
assert guess([[1, 1, 1, 1], [1, 1, 1], [1, 1, 1, 1]])[1] == [S, A, ["T", "B"]]
# Piano underneath is left out; hymn style
assert guess([[1, 1, 2]]) == [[["S", "A"], ["T", "B"], [], []]]
# The user's last layout wins when it fits
assert guess([[1, 1, 1, 1, 1]], [["S"], ["A1"], ["A2"], ["T"], ["B"]]) == [[S, ["A1"], ["A2"], T, B]]
# Half the systems merge tenors and basses: the SATB layout the user had decides
assert guess([[1, 1, 1], [1, 1, 1, 1]], [S, A, T, B]) == [[S, A, ["T", "B"]], [S, A, T, B]]
assert guess([[1, 1, 1], [1, 1, 1, 1]])[0] == [S, A, ["T", "B"]]
# Grand staves are skipped unless the last layout read a piano or organ
assert guess([[1, 1, 1, 1, 2]]) == [[S, A, T, B, [], []]]
pno = [S, A, T, B, ["PnoR"], ["PnoL"]]
assert guess([[1, 1, 1, 1, 2], [1, 1, 1, 1, 2]], pno) == [pno, pno]
assert guess([[1, 2]], [["S"], ["PnoR"], ["PnoL"]]) == [[S, ["PnoR"], ["PnoL"]]]
assert guess([[2]], [["PnoR"], ["PnoL"]]) == [[["PnoR"], ["PnoL"]]]
org = [["S", "A"], ["T", "B"], ["OrgR"], ["OrgL"], ["Ped"]]
assert guess([[1, 1, 2, 1]], org) == [org]
# An old "+ piano" layout with empty lines, now with the piano read
assert guess([[1, 1, 2]], [["S", "A"], ["T", "B"], [], [], ["PnoR"]])[0] == [["S", "A"], ["T", "B"], ["PnoR"], ["PnoL"]]
print("PASS: staff map guesses")

from choirscan.staffmap import parse_name, names_from_words  # noqa: E402
cases = {
    "Soprano": ["S"], "S.": ["S"], "Sop. I": ["S1"], "Soprano 2": ["S2"], "S1": ["S1"], "T. I II": ["T1", "T2"],
    "Tenor Bass": ["T", "B"], "T. B.": ["T", "B"], "TB": ["T", "B"], "S.A.": ["S", "A"], "Men": ["T", "B"],
    "Bar.": ["Br"], "Solo": ["Solo"], "Soprano Solo": ["Solo"], "Piano": [], "Org.": [], "A": ["A"], "a tempo": None,
    "the Lord": None, "Ten.": ["T"], "Alto 1 2": ["A1", "A2"], "C": None, "5": None,
}
for text, want in cases.items():
    got = parse_name(text)
    assert got == want, (text, got, want)

# Names sit left of where each staff starts; the second staff here shows nothing
words = [dict(text="Tenor", left=10, top=105, right=80, bottom=125), dict(text="I", left=85, top=105, right=90, bottom=125),
         dict(text="the", left=300, top=150, right=330, bottom=165)]
assert names_from_words([[(100, 140, 120, 900, 1), (200, 240, 120, 900, 1)]], words) == [[["T1"], None]]
from choirscan.staffmap import apply_names  # noqa: E402
assert apply_names([[["S"], ["PnoR"], ["PnoL"]]], [[["T"], [], None]]) == [[["T"], ["PnoR"], ["PnoL"]]]
assert apply_names([[["S"], [], []]], [[None, [], None]]) == [[["S"], [], []]]
print("PASS: staff names")

# Printed names on real scores: marks, glued or split words, leading numbers
for text, want in {"*SOPRANO": ["S"], "7 S.": ["S"], "BARITONESOLO": ["Solo"], "TEN OR": ["T"], "Tenor I": ["T1"]}.items():
    got = parse_name(text)
    assert got == want, (text, got, want)

from choirscan.staffmap import label_systems  # noqa: E402
N = None
# Printed names win, and a system without names keeps the parts of the one before
# when it has as many lines, even when another layout with that count exists
rows = [[1, 1, 1, 1, 1, 2], [1, 1, 1, 1, 1, 2], [1, 1, 1, 1, 1, 2]]
names = [[["Solo"], S, A, T, B, [], N], [S, ["A1"], ["A2"], T, B, [], N], [N] * 6]
got = label_systems(rows, names)
assert got[0][:5] == [["Solo"], S, A, T, B], got
assert got[1][:5] == [S, ["A1"], ["A2"], T, B], got
assert got[2] == got[1], got
# A solo with organ only, after a solo system: the lone sung staff is the solo
got = label_systems([[1, 1, 1, 1, 1, 2], [1, 2]], [[["Solo"], S, A, T, B, [], N], [N, N, N]])
assert got[1][0] == ["Solo"], got
# A single unnamed staff in a choral piece is a unison line for the choir
got = label_systems([[1], [2], [1]], [[N], [N, N], [N]], sung=[[True], [True], [True]])
assert got[1] == [["S", "A"], ["T", "B"]], got
assert got[0] == got[2] == [["S", "A", "T", "B"]], got
# A soprano-only opening, named, then the choir joins
got = label_systems([[1], [1, 1, 1, 1]], [[S], [S, A, T, B]])
assert got == [[S], [S, A, T, B]], got
print("PASS: labels per system")

# Older editions: Canto/Quinto/Basso, two staves with the same name, short names after
assert parse_name("Canto") == ["S"] and parse_name("Basso continuo") == [] and parse_name("Quinto") == ["?"]
got = label_systems([[1, 1, 1, 1, 1]] * 2, [[["S"], ["?"], ["A"], ["T"], ["B"]], [N, N, ["A"], ["T"], ["B"]]])
assert got == [[["S1"], ["S2"], A, T, B]] * 2, got
got = label_systems([[1, 1, 1, 1, 1]] * 2, [[S, A, T, T, B], [S, A, T, N, B]])
assert got == [[S, A, ["T1"], ["T2"], B]] * 2, got
# New names that differ from the line before aren't renumbered from it
got = label_systems([[1, 1, 1, 1, 1]] * 2, [[S, ["A1"], ["A2"], T, B], [["Solo"], S, A, T, B]])
assert got[1] == [["Solo"], S, A, T, B], got
print("PASS: older and repeated names")

# A braced S/A pair with words under each staff, before the full choir: S / A, not SA / TB
from choirscan.staffmap import _starts_with_name  # noqa: E402
# (two treble clefs: open_pairs), even when the last layout used was SA / TB
rows = [[2], [2], [2], [1, 1, 1, 1], [1, 1, 1, 1]]
sung_flags = [[True], [True], [True], [True] * 4, [True] * 4]
names5 = [[N, N]] * 3 + [[N] * 4] * 2
got = label_systems(rows, names5, [["S", "A"], ["T", "B"]], sung=sung_flags, open_pairs=[[True]] * 3 + [[False] * 4] * 2)
assert got[0] == got[1] == got[2] == [S, A] and got[3] == [S, A, T, B], got
got = label_systems(rows, names5, sung=sung_flags, open_pairs=[[False]] * 3 + [[False] * 4] * 2)
assert got[0] == [["S", "A"], ["T", "B"]], got
# Words above a staff count as its name only when the line opens with one
assert _starts_with_name("BARITONE SOLO") and _starts_with_name("Sopranos only") and _starts_with_name("Tutti")
assert not _starts_with_name("With extreme ten derness,") and not _starts_with_name("moving forward")
print("PASS: braced voices and tempo lines")

# Voice order: an unnamed staff above a staff named Alto is the soprano, not a guessed T
got = label_systems([[1, 1]], [[N, A]])
assert got == [[S, A]], got
got = label_systems([[1, 1, 1]], [[S, N, B]])
assert got[0][1] in (A, T), got
print("PASS: voice order")

# Note ranges after reading: clear cases only
from choirscan.ranges import crossed, suggest_for  # noqa: E402
low_treble = [58, 60, 60, 59, 57, 60, 62, 60, 58]  # around C4
mid_treble = [62, 64, 65, 64, 62, 60, 64, 65, 67]  # a second soprano's D4-G4
assert suggest_for(["S"], low_treble, "G") == ["A"]
assert suggest_for(["S2"], mid_treble, "G") is None
assert suggest_for(["B"], mid_treble, "G") == ["T"]  # basses aren't written in treble clef
assert suggest_for(["A"], [57, 59, 60, 62, 60, 59, 57, 55, 60], "F") == ["T"]
assert suggest_for(["T"], [43, 45, 45, 47, 45, 43, 47, 48, 45], "F") == ["B"]
assert suggest_for(["T"], [72, 74, 72, 71, 74, 76, 72, 74, 72], "G") is None  # tenors in octave-treble sit high
assert suggest_for(["S"], low_treble[:4], "G") is None  # too few notes to tell
# The "Soprano" staff with the alto's notes and the "Alto" staff with the soprano's swap
assert crossed([(0, ["S"], 72, "G"), (1, ["A"], 64, "G")]) == {}
assert crossed([(0, ["A"], 72, "G"), (1, ["S"], 64, "G")]) == {0: ["S"], 1: ["A"]}
print("PASS: note ranges")

# "Choir" on one treble staff is the upper voices' melody; on a bass staff the men's
from choirscan.staffmap import _whole_choir, ALL  # noqa: E402
assert _whole_choir([1, 2], [[ALL], [], []], ["S", "A", "T", "B"], ["treble", "treble", "bass"])[0] == ["S", "A"]
assert _whole_choir([1], [[ALL]], ["S", "A", "T", "B"], ["bass"])[0] == ["T", "B"]
assert _whole_choir([1], [[ALL]], ["S", "A", "T", "B"], None)[0] == ["S", "A", "T", "B"]
print("PASS: choir staff by clef")

# Hymnals: "Melody" is the tune everyone sings, a "Descant" over it a line of its own; a
# verse in SA / TB (another clef) after them isn't the same parts again
assert parse_name("Melody") == ["="] and parse_name("Melody (a tempo)") == ["="] and parse_name("Descant") == ["Solo"]
assert parse_name("Alto (Melody)") == ["A"]
got = label_systems([[2], [2], [2]], [[["Solo"], ["="]], [N, N], [N, N]],
                    clefs=[["treble", "treble"], ["treble", "treble"], ["treble", "bass"]])
assert got[0] == got[1] == [["Solo"], ["S", "A", "T", "B"]] and got[2] != got[1], got
print("PASS: melody and descant")
