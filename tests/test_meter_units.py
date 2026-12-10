"""Time signatures in music whose meter changes often (Chilcott's "Shepherd's Carol", 2026-12-08).

homr reads only a time signature's bottom number and guessed the top one from the median bar
length, and dropped a change whose bottom number stayed the same (7/8 then 9/8). Staves that
show no time signature kept the old meter. choirscan.meter takes the top number from the bars
and gives every part the same time signatures.
"""
import os, sys
import xml.etree.ElementTree as ET
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
from choirscan.pipeline import Span  # noqa: E402  (first: sets up homr)
from choirscan import meter  # noqa: E402
from homr.music_xml_generator import XmlGeneratorArguments, generate_xml  # noqa: E402
from homr.transformer.vocabulary import EncodedSymbol, empty, remove_duplicated_symbols  # noqa: E402

failures = []


def check(name, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f": got {got}, want {want}"))
    if not ok:
        failures.append(name)


def S(r, p="."):
    note = r.startswith(("note", "rest"))
    return EncodedSymbol(r, p, lift=empty if note else ".", articulation=empty if note else ".",
                         slur=empty if note else ".", position="upper" if r.startswith(("note", "rest", "clef")) else ".")


def eighths(n):
    return [S("note_8", "C5") for _ in range(n)]


def times(part):
    out, cur = [], None
    for m in part.findall("measure"):
        t = m.find("attributes/time")
        if t is not None:
            cur = f'{t.findtext("beats")}/{t.findtext("beat-type")}'
        out.append(cur)
    return out


# 6/8, 7/8, 9/8, 3/8: only "/8" is read, so homr kept one time signature for all four bars
symbols = [S("clef_G2"), S("keySignature_0"), S("timeSignature/8"), *eighths(6), S("barline"),
           S("timeSignature/8"), *eighths(7), S("barline"), S("timeSignature/8"), *eighths(9), S("barline"),
           S("timeSignature/8"), *eighths(3), S("barline")]
kept = [s for s in remove_duplicated_symbols(symbols) if s.rhythm.startswith("timeSignature")]
check("a time signature after music is kept even with the same bottom number", len(kept), 4)
# A courtesy time signature at the end of a system, then the same at the start of the next
courtesy = [S("clef_G2"), S("timeSignature/8"), *eighths(6), S("barline"), S("timeSignature/4"),
            S("clef_G2"), S("timeSignature/4"), *eighths(6), S("barline")]
kept = [s for s in remove_duplicated_symbols(courtesy) if s.rhythm.startswith("timeSignature")]
check("a courtesy time signature and the next system's one count once", len(kept), 2)

xml = generate_xml(XmlGeneratorArguments(False, None, None), [remove_duplicated_symbols(symbols)], "")
meter.unify(xml)
check("each bar's top number comes from its length", times(xml.find("part")), ["6/8", "7/8", "9/8", "3/8"])

# Two staves: the lower one shows no time signatures (homr missed them there) and has a
# misread bar; the meter comes from the bars where the time signatures are printed
upper = [S("clef_G2"), S("timeSignature/4"), *[S("note_4", "C5")] * 3, S("barline"),
         S("timeSignature/8"), *eighths(6), S("barline"), S("timeSignature/4"), *[S("note_4", "C5")] * 2, S("barline")]
lower = [S("clef_G2"), *[S("note_4", "C4")] * 3, S("barline"), *eighths(6), S("barline"),
         *[S("note_4", "C4")] * 2, S("barline")]
xml = generate_xml(XmlGeneratorArguments(False, None, None), [upper, lower], "")
meter.unify(xml)
got = [times(p) for p in xml.findall("part")]
check("every part gets the same time signatures", got, [["3/4", "6/8", "2/4"]] * 2)

# Systems laid end to end: part 1 sits out the second system (spans), and its whole-bar rest
# takes the length of the bar
score = ET.fromstring("""<score-partwise><part id="P1">
<measure number="1"><attributes><divisions>2</divisions><time><beats>3</beats><beat-type>4</beat-type></time></attributes>
<note><pitch><step>C</step><octave>5</octave></pitch><duration>6</duration></note></measure>
<measure number="2"><note><rest measure="yes"/><duration>6</duration></note></measure></part>
<part id="P2">
<measure number="1"><attributes><divisions>2</divisions><time><beats>3</beats><beat-type>4</beat-type></time></attributes>
<note><pitch><step>C</step><octave>4</octave></pitch><duration>6</duration></note></measure>
<measure number="2"><attributes><time><beats>2</beats><beat-type>4</beat-type></time></attributes>
<note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration></note></measure></part></score-partwise>""")
meters = meter.unify(score, [{0: Span(0, 1), 1: Span(0, 1)}, {0: Span(1, 1), 1: Span(1, 1)}])
check("score meters", meters, [(3, 4), (2, 4)])
p1 = score.find("part")
check("a part without the printed change gets it", times(p1), ["3/4", "2/4"])
check("its whole-bar rest takes the bar's length", p1.findall("measure")[1].findtext("note/duration"), "4")

# A pickup doesn't set the meter of the bars after it
pick = [S("clef_G2"), S("timeSignature/8"), S("note_8", "D4"), S("barline"), *eighths(6), S("barline"),
        *eighths(6), S("barline")]
xml = generate_xml(XmlGeneratorArguments(False, None, None), [pick], "")
meter.unify(xml)
check("a pickup bar keeps the meter of the bars after it", times(xml.find("part")), ["6/8"] * 3)

# A part resting in the pickup keeps a pickup-long rest (so the bar still reads as a pickup)
rest_part = [S("clef_G2"), S("rest_8"), S("barline"), *[S("rest_4")] * 3, S("barline"), *[S("rest_4")] * 3, S("barline")]
xml = generate_xml(XmlGeneratorArguments(False, None, None), [pick, rest_part], "")
second = xml.findall("part")[1].find("measure")
for n in second.findall("note"):
    n.find("rest").set("measure", "yes")
meter.unify(xml)
check("a resting part's pickup stays pickup-long", second.findtext("note/duration"),
      xml.find("part").find("measure").findtext("note/duration"))

# Kevin's phone, Shepherd's Carol bars 4 and 42: a 2/4 bar (two quarters) on a piano staff
# whose left hand rests; homr wrote that whole-bar rest as the old 3/4 bar (a dotted half)
score = ET.fromstring("""<score-partwise><part id="P1">
<measure number="1"><attributes><divisions>4</divisions><time><beats>3</beats><beat-type>4</beat-type></time></attributes>
<note><pitch><step>C</step><octave>5</octave></pitch><duration>12</duration><voice>1</voice><staff>1</staff></note>
<backup><duration>12</duration></backup>
<note><pitch><step>C</step><octave>3</octave></pitch><duration>12</duration><voice>5</voice><staff>2</staff></note></measure>
<measure number="2"><attributes><time><beats>2</beats><beat-type>4</beat-type></time></attributes>
<note><rest/><duration>12</duration><voice>5</voice><staff>2</staff></note>
<backup><duration>12</duration></backup>
<note><pitch><step>D</step><octave>5</octave></pitch><duration>4</duration><voice>1</voice><staff>1</staff></note>
<note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration><voice>1</voice><staff>1</staff></note></measure>
<measure number="3"><attributes><time><beats>3</beats><beat-type>4</beat-type></time></attributes>
<note><pitch><step>B</step><octave>4</octave></pitch><duration>12</duration><voice>1</voice><staff>1</staff></note></measure>
</part></score-partwise>""")
check("a whole-bar rest in one hand doesn't stretch a 2/4 bar", meter.unify(score), [(3, 4), (2, 4), (3, 4)])
# But a voice of several rests is real evidence, and a bar of only a rest keeps its length
check("a voice of rests still counts",
      meter._measure_length(ET.fromstring("""<measure><note><rest/><duration>4</duration><voice>2</voice></note>
<note><rest/><duration>4</duration><voice>2</voice></note><note><rest/><duration>4</duration><voice>2</voice></note>
<backup><duration>12</duration></backup><note><pitch><step>C</step><octave>5</octave></pitch><duration>8</duration>
<voice>1</voice></note></measure>"""), 4), (3, True))

# Lamb of God (Haugen, Kevin 2026-12-08): a "4/4" printed over the closing bars of rest. The
# number reader (homr.number_recognition) read both numbers: they are used as printed, also
# where no bar can be measured, and kept on the second pass over the singers' parts
def lamb():
    note = "<note><pitch><step>C</step><octave>5</octave></pitch><duration>3</duration></note>"
    rest = "<note><rest measure=\"yes\"/><duration>3</duration></note>"
    return ET.fromstring(
        "<score-partwise><part id=\"P1\">"
        "<measure><attributes><divisions>1</divisions><time read=\"yes\"><beats>3</beats><beat-type>4</beat-type></time></attributes>"
        + note + "</measure><measure>" + note + "</measure>"
        "<measure><attributes><time read=\"yes\"><beats>4</beats><beat-type>4</beat-type></time></attributes>" + rest + "</measure>"
        "<measure>" + rest + "</measure></part></score-partwise>")
score = lamb()
check("printed numbers read from the image win", meter.unify(score), [(3, 4), (3, 4), (4, 4), (4, 4)])
check("and stay on the next pass", meter.unify(score), [(3, 4), (3, 4), (4, 4), (4, 4)])
check("rest bars take the read length", score.findall("part/measure")[3].findtext("note/duration"), "4")
score = lamb()
for t in score.iter("time"):
    del t.attrib["read"]
check("not read: the bars can't say, the old meter stays", meter.unify(score), [(3, 4)] * 4)

# Pew Missal "Christus Vincit" (Kevin, 2026-12-08): a chant line with no barlines comes out as
# one 17-beat bar. It gets its own unprinted time signature, so it isn't a bar with too many
# beats; a pass over the finished score keeps it
quarters = "".join("<note><pitch><step>A</step><octave>4</octave></pitch><duration>1</duration><voice>1</voice></note>"
                   for _ in range(17))
two = "<note><pitch><step>F</step><octave>4</octave></pitch><duration>2</duration><voice>1</voice></note>" * 2
score = ET.fromstring(f"""<score-partwise><part id="P1">
<measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>{two}</measure>
<measure number="2">{two}</measure><measure number="3">{quarters}</measure><measure number="4">{two}</measure>
</part></score-partwise>""")
spans = [{0: Span(0, 2)}, {0: Span(2, 1)}, {0: Span(3, 1)}]
check("a chant line gets its own meter", meter.unify(score, spans), [(4, 4), (4, 4), (17, 4), (4, 4)])
t = score.find("part").findall("measure")[2].find("attributes/time")
check("not printed", t.get("print-object"), "no")
meter.unify(score)
t = score.find("part").findall("measure")[2].find("attributes/time")
check("kept on the next pass", (t.findtext("beats"), t.get("print-object")), ("17", "no"))

# Kevin's phone, Parkinson's "Ave Maria" (2026-12-09): a photocopied 3/4 whose "4" homr read
# as "8". Half + quarter and three quarters start notes on quarter beats, so it is 3/4, not 6/8
ave = [S("clef_G2"), S("timeSignature/8"), S("note_2", "G4"), S("note_4", "A4"), S("barline"),
       *[S("note_4", "B4")] * 3, S("barline"), S("note_2.", "A4"), S("barline")]
xml = generate_xml(XmlGeneratorArguments(False, None, None), [ave], "")
check("3/4 read as 6/8 is 3/4", meter.unify(xml), [(3, 4)] * 3)
# A real 6/8 (quarter + eighth, dotted quarters, eighths) stays 6/8
jig = [S("clef_G2"), S("timeSignature/8"), S("note_4", "G4"), S("note_8", "A4"), S("note_4", "B4"), S("note_8", "A4"),
       S("barline"), S("note_4.", "G4"), *eighths(3), S("barline"), *eighths(6), S("barline"),
       S("note_4", "G4"), S("note_8", "A4"), S("note_4.", "B4"), S("barline")]
xml = generate_xml(XmlGeneratorArguments(False, None, None), [jig], "")
check("a real 6/8 stays 6/8", meter.unify(xml), [(6, 8)] * 4)

if failures:
    print(f"{len(failures)} failed")
    sys.exit(1)
print("all passed")
