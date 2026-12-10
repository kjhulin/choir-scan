"""Small checks of the voice splitter, no models needed."""
import os, sys
import xml.etree.ElementTree as ET
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
from choirscan import compat  # noqa: F401,E402
from choirscan.voices import build_voice_score  # noqa: E402

def staff_part(pid, sign, line, pitches):
    notes = "".join(f"<note><pitch><step>{s}</step><octave>{o}</octave></pitch><duration>1</duration><type>quarter</type></note>"
                    for s, o in pitches)
    return (f'<part id="{pid}"><measure number="1"><attributes><divisions>1</divisions><key><fifths>0</fifths></key>'
            f"<time><beats>2</beats><beat-type>4</beat-type></time><clef><sign>{sign}</sign><line>{line}</line></clef>"
            f"</attributes>{notes}</measure></part>")

# Open score where the tenor staff uses a treble clef (homr never reports the small 8 under it)
xml = ('<score-partwise version="4.0"><part-list>'
       + "".join(f'<score-part id="P{i}"><part-name>{i}</part-name></score-part>' for i in range(1, 4))
       + "</part-list>"
       + staff_part("P1", "G", 2, [("C", 5), ("D", 5)])
       + staff_part("P2", "G", 2, [("C", 4), ("D", 4)])
       + staff_part("P3", "F", 4, [("C", 3), ("D", 3)])
       + "</score-partwise>")
score, _, _ = build_voice_score(ET.fromstring(xml), [["S"], ["T"], ["B"]])
octaves = [[int(o.text) for o in p.iter("octave")] for p in score.findall("part")]
assert octaves == [[5, 5], [3, 3], [3, 3]], octaves
tenor_clef = score.findall("part")[1].find("measure/attributes/clef")
assert tenor_clef.findtext("clef-octave-change") == "-1"
print("PASS: voice units")

# ---- Split parts (divisi) on a one-voice staff
from choirscan.voices import voice_name  # noqa: E402

def n(step, octave, dur=1, voice=1, chord=False):
    return (f"<note>{'<chord/>' if chord else ''}<pitch><step>{step}</step><octave>{octave}</octave></pitch>"
            f"<duration>{dur}</duration><voice>{voice}</voice></note>")

def r(dur=1, voice=1):
    return f"<note><rest/><duration>{dur}</duration><voice>{voice}</voice></note>"

def one_staff(measures):
    body = ""
    for i, m in enumerate(measures):
        attrs = ("<attributes><divisions>1</divisions><key><fifths>0</fifths></key><time><beats>2</beats>"
                 "<beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>") if i == 0 else ""
        body += f'<measure number="{i + 1}">{attrs}{m}</measure>'
    return ('<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>x</part-name></score-part>'
            f'</part-list><part id="P1">{body}</part></score-partwise>')

def pitches(part):
    out = []
    for m in part.findall("measure"):
        out.append([(e.findtext("pitch/step") + e.findtext("pitch/octave")) if e.find("pitch") is not None else "r"
                    for e in m.findall("note")])
    return out

def names(score):
    return [sp.findtext("part-name") for sp in score.iter("score-part")]

# Unison, then two bars of chords: Soprano 1 takes the top notes, Soprano 2 the bottom
xml = one_staff([n("C", 5) + n("D", 5),
                 n("E", 5) + n("C", 5, chord=True) + n("F", 5) + n("D", 5, chord=True),
                 n("G", 5, 2) + n("E", 5, 2, chord=True)])
score, _, vps = build_voice_score(ET.fromstring(xml), [["S"]])
used = [[v.code for v in vps]]
assert used == [["S1", "S2"]], used
assert names(score) == ["Soprano 1", "Soprano 2"], names(score)
p1, p2 = score.findall("part")
assert pitches(p1) == [["C5", "D5"], ["E5", "F5"], ["G5"]], pitches(p1)
assert pitches(p2) == [["C5", "D5"], ["C5", "D5"], ["E5"]], pitches(p2)

# Two stem directions in one bar: a held note under moving ones
xml = one_staff([n("G", 4) + n("A", 4),
                 n("C", 5, voice=1) + n("B", 4, voice=1) + "<backup><duration>2</duration></backup>" + n("E", 4, 2, voice=2),
                 n("C", 5, voice=1) + n("D", 5, voice=1) + "<backup><duration>2</duration></backup>" + r(1, 2) + n("G", 4, 1, voice=2)])
score, _, vps = build_voice_score(ET.fromstring(xml), [["T"]])
used = [[v.code for v in vps]]
assert used == [["T1", "T2"]], used
p1, p2 = score.findall("part")
# Tenors in treble clef sound an octave lower
assert pitches(p1) == [["G3", "A3"], ["C4", "B3"], ["C4", "D4"]], pitches(p1)
assert pitches(p2) == [["G3", "A3"], ["E3"], ["r", "G3"]], pitches(p2)

# Three-way split, with a bar where only two notes sound
xml = one_staff([n("E", 5) + n("C", 5, chord=True) + n("A", 4, chord=True) + n("F", 5) + n("D", 5, chord=True) + n("B", 4, chord=True),
                 n("G", 5, 2) + n("C", 5, 2, chord=True)])
score, _, vps = build_voice_score(ET.fromstring(xml), [["A"]])
used = [[v.code for v in vps]]
assert used == [["A1", "A2", "A3"]], used
parts = score.findall("part")
assert [pitches(p)[0] for p in parts] == [["E5", "F5"], ["C5", "D5"], ["A4", "B4"]]
assert [pitches(p)[1] for p in parts] == [["G5"], ["G5"], ["C5"]], [pitches(p)[1] for p in parts]

# One stray double notehead is not a split
xml = one_staff([n("C", 5) + n("E", 5, chord=True) + n("D", 5), n("E", 5, 2)])
score, _, vps = build_voice_score(ET.fromstring(xml), [["S"]])
used = [[v.code for v in vps]]
assert used == [["S"]], used

# Already-numbered voices split into a, b; names for the new codes
assert voice_name("S3") == "Soprano 3" and voice_name("T1b") == "Tenor 1b" and voice_name("Solo") == "Solo"
xml = one_staff([n("E", 5) + n("C", 5, chord=True), n("F", 5) + n("D", 5, chord=True)])
_, _, vps = build_voice_score(ET.fromstring(xml), [["S1"]])
used = [[v.code for v in vps]]
assert used == [["S1a", "S1b"]], used
print("PASS: split parts")

# ---- Piano: one grand staff part, two layers in the right hand, chords in the left
from choirscan.voices import is_keyboard  # noqa: E402

def sn(step, octave, dur=1, voice=1, staff=1, chord=False):
    return (f"<note>{'<chord/>' if chord else ''}<pitch><step>{step}</step><octave>{octave}</octave></pitch>"
            f"<duration>{dur}</duration><voice>{voice}</voice><staff>{staff}</staff></note>")

grand = ('<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>'
         '<part id="P1"><measure number="1"><attributes><divisions>1</divisions><key><fifths>0</fifths></key>'
         '<time><beats>2</beats><beat-type>4</beat-type></time><staves>2</staves>'
         '<clef number="1"><sign>G</sign><line>2</line></clef><clef number="2"><sign>F</sign><line>4</line></clef></attributes>'
         + sn("E", 5) + sn("F", 5) + '<backup><duration>2</duration></backup>'
         + sn("C", 5, 2, voice=2)
         + '<backup><duration>2</duration></backup>'
         + sn("C", 3, 2, voice=3, staff=2) + sn("G", 3, 2, voice=3, staff=2, chord=True)
         + '</measure></part></score-partwise>')
score, _, vps = build_voice_score(ET.fromstring(grand), [["PnoR"], ["PnoL"]])
assert [v.code for v in vps] == ["PnoR", "PnoL"], [v.code for v in vps]
assert names(score) == ["Piano right hand", "Piano left hand"], names(score)
rh, lh = score.findall("part")
assert pitches(rh) == [["E5", "F5", "C5"]], pitches(rh)
assert rh.find("measure/backup") is not None
assert [e.findtext("voice") for e in rh.iter("note")] == ["1", "1", "2"]
assert pitches(lh) == [["G3", "C3"]], pitches(lh)
assert lh.find("measure/note[2]/chord") is not None
assert lh.find("measure/attributes/clef/sign").text == "F"
assert score.find("part-list/score-part/midi-instrument/midi-program").text == "1"
assert not [x for p in (rh, lh) for x in p.iter("lyric")]
assert is_keyboard("Ped") and not is_keyboard("S")
print("PASS: keyboard parts")

# ---- Shared noteheads on a two-singer staff (Bach chorales, 2026-12-08): homr gives a note
# with stems up and down to one singer only; the other gets a hole with no rest printed
from choirscan.voices import SourceNote, _shared_gaps  # noqa: E402

def src(onset, dur, midi, layer):
    el = ET.fromstring("<note><rest/></note>" if midi is None else "<note><pitch><step>A</step><octave>3</octave></pitch></note>")
    return SourceNote(el, 0, onset, dur, midi, layer, False)

tenor = [src(0, 2, 57, "1"), src(2, 2, 59, "1"), src(4, 2, 60, "1"), src(6, 2, 62, "1")]
bass = [src(2, 2, 55, "2"), src(4, 2, 53, "2"), src(6, 2, 55, "2")]  # A3 at the start shared
got = [(n.onset, n.midi, n.layer) for n in _shared_gaps(bass, tenor, lower=True)]
assert got == [(0, 57, "2")], got
bass_mid = [src(0, 2, 57, "2"), src(4, 2, 53, "2"), src(6, 2, 55, "2")]  # hole on beat 2
got = [(n.onset, n.midi) for n in _shared_gaps(bass_mid, tenor, lower=True)]
assert got == [(2, 59)], got
bass_rest = [src(0, 2, None, "2")] + bass  # a printed rest: the bass really rests
assert _shared_gaps(bass_rest, tenor, lower=True) == []
far = [src(0, 2, 76, "1")] + tenor[1:]  # an E5 is no bass note
assert _shared_gaps(bass, far, lower=True) == []
alto = [src(0, 2, 64, "2"), src(4, 4, 62, "2")]
soprano = [src(0, 2, 67, "1"), src(2, 2, 65, "1"), src(4, 4, 67, "1")]  # alto's hole: the soprano's F
got = [(n.onset, n.midi) for n in _shared_gaps(alto, soprano, lower=True)]
assert got == [(2, 65)], got
print("PASS: shared noteheads")

# ---- Divisi on a shared staff (Pietà, 2026-12-08): T and B on one bass-clef staff, the tenor
# divides on the last chord (two noteheads on the up stem, "div."), the bass stems down
from choirscan.voices import build_mapped, Slot  # noqa: E402

def tb_part(pid, bars):
    """bars: list of (up-stem chords, down-stem notes), each a list of ([(step, octave)...], dur)."""
    out = [f'<part id="{pid}">']
    for i, (up, down) in enumerate(bars):
        out.append(f'<measure number="{i + 1}">')
        if i == 0:
            out.append('<attributes><divisions>1</divisions><key><fifths>0</fifths></key>'
                       '<time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>F</sign><line>4</line></clef></attributes>')
        for layer, notes in (("1", up), ("2", down)):
            if not notes:
                continue
            if layer == "2" and up:
                out.append(f"<backup><duration>{sum(d for _, d in up)}</duration></backup>")
            for chord, dur in notes:
                for j, (s, o) in enumerate(chord):
                    out.append(f"<note>{'<chord/>' if j else ''}<pitch><step>{s}</step><octave>{o}</octave></pitch>"
                               f"<duration>{dur}</duration><voice>{layer}</voice></note>")
        out.append("</measure>")
    return "".join(out) + "</part>"

def score_of(*parts):
    return ET.fromstring('<score-partwise version="4.0"><part-list>'
                         + "".join(f'<score-part id="{p}"><part-name>{p}</part-name></score-part>' for p, _ in parts)
                         + "</part-list>" + "".join(tb_part(p, b) for p, b in parts) + "</score-partwise>")

def by_name(score):
    return {p_name: pitches(p) for p_name, p in zip(names(score), score.findall("part"))}

bars = [([([("C", 4)], 4)], [([("C", 3)], 4)]),
        ([([("D", 4), ("B", 3)], 4)], [([("G", 2)], 4)])]  # div. on a whole-note chord
score, _, vps = build_voice_score(score_of(("P1", bars)), [["T", "B"]])
got = by_name(score)
assert got == {"Tenor 1": [["C4"], ["D4"]], "Tenor 2": [["C4"], ["B3"]], "Bass": [["C3"], ["G2"]]}, got

# The same staff labelled T1, T2, B by hand
score, _, _ = build_voice_score(score_of(("P1", bars)), [["T1", "T2", "B"]])
got = by_name(score)
assert got == {"Tenor 1": [["C4"], ["D4"]], "Tenor 2": [["C4"], ["B3"]], "Bass": [["C3"], ["G2"]]}, got

# Hymnal style: both voices on one stem as chords; a 3-note chord = one note per singer
hymn = [([([("C", 4), ("C", 3)], 4)], []), ([([("D", 4), ("B", 3), ("G", 2)], 4)], [])]
score, _, _ = build_voice_score(score_of(("P1", hymn)), [["T1", "T2", "B"]])
got = by_name(score)
assert got == {"Tenor 1": [["C4"], ["D4"]], "Tenor 2": [["C4"], ["B3"]], "Bass": [["C3"], ["G2"]]}, got

# One short stray chord is no divisi
stray = [([([("C", 4), ("E", 4)], 1), ([("D", 4)], 3)], [([("C", 3)], 4)])]
score, _, _ = build_voice_score(score_of(("P1", stray)), [["T", "B"]])
assert names(score) == ["Tenor", "Bass"], names(score)

# Labelled T, B in one system and T1, T2, B in the next: one Tenor 1 and one Tenor 2 line
# through both, no separate "Tenor" part
plain = [([([("E", 3)], 4)], [([("C", 3)], 4)])]
score, _, _ = build_mapped(score_of(("P1", plain), ("P2", bars[1:])),
                           [[["T", "B"]], [["T1", "T2", "B"]]], [{0: Slot(0, 1)}, {1: Slot(0, 1)}])
got = by_name(score)
assert got == {"Tenor 1": [["E3"], ["D4"]], "Tenor 2": [["E3"], ["B3"]], "Bass": [["C3"], ["G2"]]}, got
print("PASS: divisi on a shared staff")

# ---- Notes on the other singer's stem (Lamb of God, Haugen, Kevin's phone photo 2026-12-08):
# S and A on one staff, T and B on another, 3/4, divisions 2 (eighths)
def two_layer(up, down, divisions=2, beats=3, clef="G2"):
    """up, down: lists of (pitch or "r", dur) or ([pitches], dur) for a chord; one bar."""
    out = [f'<part id="P1"><measure number="1"><attributes><divisions>{divisions}</divisions><key><fifths>0</fifths></key>'
           f'<time><beats>{beats}</beats><beat-type>4</beat-type></time><clef><sign>{clef[0]}</sign><line>{clef[1]}</line></clef></attributes>']
    for layer, notes in (("1", up), ("2", down)):
        if layer == "2":
            out.append(f"<backup><duration>{sum(d for _, d in up)}</duration></backup>")
        for p, dur in notes:
            if p == "r":
                out.append(f"<note><rest/><duration>{dur}</duration><voice>{layer}</voice></note>")
                continue
            for j, q in enumerate(p if isinstance(p, list) else [p]):
                conf = ' homr-conf="0.612"' if q.endswith("?") else ""  # homr unsure of it
                q = q.rstrip("?")
                out.append(f"<note{conf}>{'<chord/>' if j else ''}<pitch><step>{q[0]}</step><octave>{q[-1]}</octave>"
                           + (f"<alter>-1</alter>" if "b" in q[1:] else "")
                           + f"</pitch><duration>{dur}</duration><voice>{layer}</voice></note>")
    out.append("</measure></part>")
    return ET.fromstring('<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>x</part-name>'
                         "</score-part></part-list>" + "".join(out) + "</score-partwise>")

# "have": the soprano's G4 and the alto's C4 on one up stem after the alto's held F4 (no rest printed)
sa = two_layer([("F4", 6), ("r", 1), (["G4", "C4"], 1)], [("F4", 6)], beats=4)
got = by_name(build_voice_score(sa, [["S", "A"]])[0])
assert got == {"Soprano": [["F4", "r", "G4"]], "Alto": [["F4", "r", "C4"]]}, got
# "mer-cy": the alto's Bb3 also on the soprano's stem: dropped there, the alto sings it already
sa = two_layer([("F4", 2), (["D4", "Bb3"], 2), ("Eb4", 1), ("D4", 1)], [("D4", 1), ("C4", 1), ("Bb3", 2), ("Bb3", 2)])
got = by_name(build_voice_score(sa, [["S", "A"]])[0])
assert got == {"Soprano": [["F4", "D4", "E4", "D4"]], "Alto": [["D4", "C4", "B3", "B3"]]}, got
# The tenor's G3 on the bass's down stem, where the tenor's bar stops a beat early
tb = two_layer([("Bb3", 2), ("Bb3", 1), ("A3", 1)], [("D3", 1), ("Eb3", 1), ("F3", 2), (["G3", "C3"], 2)], clef="F4")
got = by_name(build_voice_score(tb, [["T", "B"]])[0])
assert got == {"Tenor": [["B3", "B3", "A3", "G3"]], "Bass": [["D3", "E3", "F3", "C3"]]}, got
assert names(build_voice_score(tb, [["T", "B"]])[0]) == ["Tenor", "Bass"]
# A rest printed for the tenor there: the chord is the bass's own (left alone)
tb = two_layer([("Bb3", 2), ("Bb3", 1), ("A3", 1), ("r", 2)], [("D3", 1), ("Eb3", 1), ("F3", 2), (["G3", "C3"], 2)], clef="F4")
got = by_name(build_voice_score(tb, [["T", "B"]])[0])
assert got["Tenor"] == [["B3", "B3", "A3", "r"]], got
# A shared F3 (stems up and down) read as A3 for the bass, above the tenor's F3, homr unsure
tb = two_layer([("Bb3", 2), ("A3", 3), ("F3", 1)], [("F3", 4), ("F3", 1), ("A3?", 1)], clef="F4")
got = by_name(build_voice_score(tb, [["T", "B"]])[0])
assert got == {"Tenor": [["B3", "A3", "F3"]], "Bass": [["F3", "F3", "F3"]]}, got
# The bass really above the tenor (Bach, BWV 114.7), homr sure of it: kept
tb = two_layer([("Bb3", 2), ("A3", 3), ("F3", 1)], [("F3", 4), ("F3", 1), ("A3", 1)], clef="F4")
got = by_name(build_voice_score(tb, [["T", "B"]])[0])
assert got["Bass"] == [["F3", "F3", "A3"]], got
print("PASS: notes on the other singer's stem")
