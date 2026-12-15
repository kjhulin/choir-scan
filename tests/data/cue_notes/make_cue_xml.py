"""Writes a small hymn (our own words and tune) with verse-specific cue notes and a dashed tie.
import sys
STEPS = {"C":0}
def pitch(p):
    return f"<pitch><step>{p[0]}</step><octave>{p[-1]}</octave></pitch>"
TYPES = {1: "eighth", 2: "quarter", 4: "half", 6: "half", 8: "whole"}
def note(p, d, lyr=None, cue=False, voice=1, stem=None, tie=None, dashed=False, syl=None):
    s = "<note>"
    if cue: s += "<cue/>"
    s += pitch(p)
    if not cue: s += f"<duration>{d}</duration>"
    else: s += f"<duration>{d}</duration>"
    if tie: s += f'<tie type="{tie}"/>'
    s += f"<voice>{voice}</voice>"
    s += f'<type{" size=\"cue\"" if cue else ""}>{TYPES[d]}</type>'
    if d == 6: s += "<dot/>"
    if stem: s += f"<stem>{stem}</stem>"
    if tie:
        s += f'<notations><tied type="{tie}"{" line-type=\"dashed\"" if dashed else ""}/></notations>'
    for v, t in sorted((lyr or {}).items()):
        sy = "single"
        if t.endswith("-"): sy, t = ("begin" if not t.startswith("-") else "middle"), t.strip("-")
        elif t.startswith("-"): sy, t = "end", t.strip("-")
        s += f'<lyric number="{v}"><syllabic>{sy}</syllabic><text>{t}</text></lyric>'
    return s + "</note>"

bars = []
L = lambda a, b, c: {1: a, 2: b, 3: c}
bars.append([note("G4", 2, L("1. Come", "2. Sing", "3. Rise")), note("A4", 2, L("all", "out", "up")),
             note("B4", 2, L("who", "with", "and")), note("G4", 2, L("seek", "joy", "go"))])
bars.append([note("D5", 4, L("the", "and", "to")), note("B4", 4, L("Lord", "praise", "serve"))])
# bar 3: whole note for verses 1 and 3, two small quarters + half for verse 2
bars.append([note("A4", 8, {1: "now", 3: "all"}, stem=None, voice=1),
             "<backup><duration>8</duration></backup>",
             note("A4", 2, {2: "his"}, cue=True, voice=2, stem="down"),
             note("A4", 2, {2: "ho-"}, cue=True, voice=2, stem="down"),
             note("A4", 4, {2: "-ly"}, cue=True, voice=2, stem="down")])
bars.append([note("G4", 4, L("and", "and", "your")), note("B4", 4, L("sing", "say", "days"))])
bars.append(["<print new-system=\"yes\"/>", note("C5", 2, L("with", "in", "in")), note("B4", 2, L("all", "all", "all")),
             note("A4", 2, L("your", "the", "you")), note("G4", 2, L("heart", "earth", "do"))])
# bar 6: verse 3 sings two small quarters where the others hold a half note
bars.append([note("A4", 4, {1: "and", 2: "and"}, stem="up"), note("D5", 4, L("soul", "sea", "Lord"), stem="up"),
             "<backup><duration>8</duration></backup>",
             note("A4", 2, {3: "for"}, cue=True, voice=2, stem="down"),
             note("A4", 2, {3: "the"}, cue=True, voice=2, stem="down"),
             "<forward><duration>4</duration><voice>2</voice></forward>"])
# bar 7: dashed tie, verse 2 sings the tied note again
bars.append([note("B4", 4, {1: "be-", 2: "ev-", 3: "a-"}, tie="start", dashed=True),
             note("B4", 2, {2: "-er-"}, tie="stop", dashed=True),
             note("A4", 2, {1: "-fore", 2: "-more", 3: "-men"})])
bars.append([note("G4", 8, L("him.", "Lord.", "Lord."))])

out = ['<?xml version="1.0" encoding="UTF-8"?>',
       '<score-partwise version="4.0"><work><work-title>Cue Note Hymn</work-title></work>',
       '<part-list><score-part id="P1"><part-name>Melody</part-name></score-part></part-list><part id="P1">']
for i, b in enumerate(bars):
    out.append(f'<measure number="{i+1}">')
    if i == 0:
        out.append("<attributes><divisions>2</divisions><key><fifths>1</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>")
    out.extend(b)
    if i == len(bars) - 1:
        out.append('<barline location="right"><bar-style>light-heavy</bar-style></barline>')
    out.append("</measure>")
out.append("</part></score-partwise>")
open(sys.argv[1], "w").write("\n".join(out))
