"""Other likely readings of the bars homr was unsure of, for the app's "Check bars" screen.

Instead of editing notes, the user picks the right reading of an unsure bar from a few
candidates drawn as music, or says none of them is right. This module writes those
candidates next to full.musicxml:

    candidates.json
    {"version": 1,
     "bars": [{"part": "P2", "measure": 12, "conf": 0.41,
               "box": {"system": 1, "x0": 410.0, "x1": 655.5, "y0": 300.2, "y1": 352.8},
               "readings": [{"score": 0.62, "label": "As read", "xml": "<measure ...>...</measure>"},
                            {"score": 0.21, "label": "G instead of A", "xml": "..."}]}]}

part and measure are as in positions.json (part ids of full.musicxml, 0-based bar index).
Reading 0 is always what full.musicxml holds; at most MAX_READINGS readings per bar, best
first after it. box is the bar's place on crop.png, for showing the printed bar; box.view,
when the staff was found on the image, is the part to show: barline to barline, with the
lyrics under it (see snippet.py).

This first version builds readings from homr's top guesses for each unsure note (pitch,
accidental, length; see decoder_inference ALTERNATIVES_BELOW) and keeps the combinations
whose notes fill the bar. A smarter ranker that also checks the other parts can replace
build() and keep this file format.
"""

from __future__ import annotations

import copy
import itertools
import json
import math
import xml.etree.ElementTree as ET
from fractions import Fraction
from typing import Any

from choirscan import snippet
from choirscan.voices import merged_attributes

UNSURE = 0.8  # same threshold as the app (positions.json conf)
MAX_READINGS = 4  # the bar as read and up to three others
MAX_NOTES = 5  # unsure notes per bar that get other options (the least sure ones)
OPTIONS_PER_NOTE = 3  # including the note as read
MIN_OPTION_SHARE = 0.02  # options much less likely than the reading itself are dropped

STEPS = "CDEFGAB"
LIFT_TO_ALTER = {"#": 1, "##": 2, "b": -1, "bb": -2, "N": 0}
KERN_TYPES = {1: "whole", 2: "half", 4: "quarter", 8: "eighth", 16: "16th", 32: "32nd", 64: "64th"}
TYPE_NAMES = {"whole": "whole note", "half": "half note", "quarter": "quarter note", "eighth": "eighth note",
              "16th": "16th note", "32nd": "32nd note", "64th": "64th note"}
ALTER_SIGNS = {-2: "𝄫", -1: "♭", 0: "", 1: "♯", 2: "𝄪"}


def _kern(token: str) -> tuple[Fraction, str, int] | None:
    """note_4. -> (duration in whole notes, MusicXML type, dots); None for tuplets, grace notes, rests."""
    if not token.startswith("note_"):
        return None
    kern = token[5:]
    if "G" in kern:
        return None
    digits = "".join(c for c in kern if c.isdigit())
    if not digits or int(digits) not in KERN_TYPES:
        return None
    base = int(digits)
    dots = kern.count(".")
    d = Fraction(1, base) * (2 - Fraction(1, 2**dots))
    return d, KERN_TYPES[base], dots


def _pitch_token(token: str) -> tuple[str, int] | None:
    """C4 -> ("C", 4)."""
    if len(token) != 2 or token[0] not in STEPS or not token[1].isdigit():
        return None
    return token[0], int(token[1])


def _key_alters(fifths: int) -> dict[str, int]:
    sharps, flats = "FCGDAEB", "BEADGCF"
    out = dict.fromkeys(STEPS, 0)
    for s in sharps[: max(0, fifths)]:
        out[s] = 1
    for s in flats[: max(0, -fifths)]:
        out[s] = -1
    return out


def _name(step: str, alter: int) -> str:
    return step + ALTER_SIGNS.get(alter, "")


class _Bar:
    """One measure of one part, with the timing of its notes."""

    def __init__(self, measure: ET.Element, divisions: int, fifths: int, beats: Fraction) -> None:
        self.el = measure
        self.divisions = divisions
        self.fifths = fifths
        self.beats = beats  # bar length in whole notes from the time signature
        self.simple = measure.find("backup") is None and measure.find("forward") is None
        # (onset in whole notes, main note, chord followers)
        self.notes: list[tuple[Fraction, ET.Element, list[ET.Element]]] = []
        t = 0
        for el in measure:
            if el.tag == "backup":
                t -= int(el.findtext("duration", "0"))
            elif el.tag == "forward":
                t += int(el.findtext("duration", "0"))
            elif el.tag == "note":
                if el.find("grace") is not None or el.find("cue") is not None:
                    continue
                if el.find("chord") is not None:
                    if self.notes:
                        self.notes[-1][2].append(el)
                    continue
                self.notes.append((Fraction(t, divisions * 4), el, []))
                t += int(el.findtext("duration", "0"))
        self.length = Fraction(t, divisions * 4)


def _options(bar: _Bar, note: ET.Element, anchor: Any) -> list[tuple[float, str, dict]]:
    """(probability, label, change) for one unsure note: the note as read first, then homr's
    other guesses. A change is {"pitch": (step, alter, octave)} or {"length": (dur, type, dots)}."""
    alts = anchor.alternatives or {}
    rhythm, pitch, lift = alts.get("rhythm") or [], alts.get("pitch") or [], alts.get("lift") or []
    if not rhythm or not pitch or not lift:
        return [(1.0, "", {})]
    p_r, p_p, p_l = rhythm[0][1], pitch[0][1], lift[0][1]
    base = p_r * p_p * p_l
    out: list[tuple[float, str, dict]] = [(base, "", {})]
    xml_pitch = note.find("pitch")
    if xml_pitch is not None:
        step = xml_pitch.findtext("step", "C")
        octave = int(xml_pitch.findtext("octave", "4"))
        alter = int(round(float(xml_pitch.findtext("alter", "0") or 0)))
        top = _pitch_token(pitch[0][0])
        key = _key_alters(bar.fifths)
        explicit = alter != key.get(step, 0)
        if top is not None:
            top_index = STEPS.index(top[0]) + 7 * top[1]
            here = STEPS.index(step) + 7 * octave
            for tok, p in pitch[1:]:
                alt = _pitch_token(tok)
                if alt is None:
                    continue
                # The same move from the note as written (the score may be an octave from homr's)
                idx = here + STEPS.index(alt[0]) + 7 * alt[1] - top_index
                new_step, new_oct = STEPS[idx % 7], idx // 7
                new_alter = alter if explicit else key.get(new_step, 0)
                label = f"{_name(new_step, new_alter)} instead of {_name(step, alter)}"
                out.append((p_r * p * p_l, label, {"pitch": (new_step, new_alter, new_oct)}))
        for tok, p in lift[1:]:
            if tok not in LIFT_TO_ALTER and tok != "_":
                continue
            new_alter = LIFT_TO_ALTER.get(tok, 0)
            if new_alter == alter:
                continue
            label = f"{_name(step, new_alter)} instead of {_name(step, alter)}"
            out.append((p_r * p_p * p, label, {"pitch": (step, new_alter, octave)}))
    # Other lengths, only when the score still has the length homr read (no repair moved it)
    top_len = _kern(rhythm[0][0])
    now = Fraction(int(note.findtext("duration", "0")), bar.divisions * 4)
    if bar.simple and top_len is not None and top_len[0] == now:
        for tok, p in rhythm[1:]:
            k = _kern(tok)
            if k is None or k[0] == now:
                continue
            if (k[0] * bar.divisions * 4).denominator != 1:
                continue
            name = ("dotted " * k[2]) + TYPE_NAMES[k[1]]
            out.append((p * p_p * p_l, f"{name} instead of {('dotted ' * top_len[2]) + TYPE_NAMES[top_len[1]]}",
                        {"length": k}))
    out = [o for o in out if o[0] >= base * MIN_OPTION_SHARE or not o[2]]
    keep, rest = out[0], sorted(out[1:], key=lambda o: -o[0])
    return [keep] + rest[: OPTIONS_PER_NOTE - 1]


def _apply(bar: _Bar, changes: list[tuple[int, dict]]) -> ET.Element:
    m = copy.deepcopy(bar.el)
    notes = [n for n in m.findall("note") if n.find("grace") is None and n.find("cue") is None]
    groups: list[list[ET.Element]] = []
    for n in notes:
        if n.find("chord") is not None and groups:
            groups[-1].append(n)
        else:
            groups.append([n])
    for index, change in changes:
        group = groups[index]
        if "pitch" in change:
            step, alter, octave = change["pitch"]
            p = group[0].find("pitch")
            p.find("step").text = step
            p.find("octave").text = str(octave)
            a = p.find("alter")
            if alter:
                if a is None:
                    a = ET.Element("alter")
                    p.insert(1, a)
                a.text = str(alter)
            elif a is not None:
                p.remove(a)
            acc = group[0].find("accidental")
            if acc is not None:
                group[0].remove(acc)
        if "length" in change:
            dur, kind, dots = change["length"]
            for n in group:
                n.find("duration").text = str(int(dur * bar.divisions * 4))
                t = n.find("type")
                if t is not None:
                    t.text = kind
                for d in n.findall("dot"):
                    n.remove(d)
                if t is not None:
                    at = list(n).index(t) + 1
                    for i in range(dots):
                        n.insert(at + i, ET.Element("dot"))
    return m


def _length(bar: _Bar, changes: list[tuple[int, dict]]) -> Fraction:
    total = bar.length
    for index, change in changes:
        if "length" in change:
            note = bar.notes[index][1]
            total += change["length"][0] - Fraction(int(note.findtext("duration", "0")), bar.divisions * 4)
    return total


def _xml(measure: ET.Element) -> str:
    m = copy.deepcopy(measure)
    for note in m.iter("note"):
        note.attrib.pop("homr-position", None)  # ours, not MusicXML (see app._write)
        note.attrib.pop("homr-conf", None)
    for t in m.iter("time"):
        t.attrib.pop("read", None)  # ours (choirscan.meter)
    return ET.tostring(m, encoding="unicode").strip()


def _box(placed: dict[str, Any], pid: str, measure: int, gray: Any = None) -> dict[str, Any] | None:
    all_notes = placed.get("notes", {})
    notes = all_notes.get(pid, [])
    here = [n for n in notes if n["measure"] == measure]
    mates = {v for s in placed.get("staffs", []) if pid in s.get("voices", []) for v in s["voices"]} - {pid}
    if not here:
        # Nothing of this part placed in the bar (rests only, or its notes were placed for the
        # other voice it shares a staff with): the bar's notes of its staff-mates show where it is
        here = [n for q in sorted(mates) for n in all_notes.get(q, []) if n["measure"] == measure]
        here = [n for n in here if n["system"] == here[0]["system"]] if here else []
    if not here:
        # Still nothing: between this part's notes in the bars around it, on one line
        prev = [n for n in notes if n["measure"] < measure]
        nxt = [n for n in notes if n["measure"] > measure]
        if not prev or not nxt:
            return None
        a = max(prev, key=lambda n: (n["measure"], n["x"]))
        b = min(nxt, key=lambda n: (n["measure"], n["x"]))
        if a["system"] != b["system"]:
            return None
        staff = next((s for s in placed.get("staffs", []) if s["system"] == a["system"] and pid in s.get("voices", [])), None)
        if staff is None:
            return None
        return {"system": a["system"], "x0": round(a["x"], 1), "x1": round(b["x"], 1),
                "y0": staff["top"], "y1": staff["bottom"]}
    system = here[0]["system"]
    staff = next(
        (s for s in placed.get("staffs", []) if s["system"] == system and pid in s.get("voices", [])), None
    )
    if staff is None:
        staff = next((s for s in placed.get("staffs", []) if s["system"] == system
                      and set(s.get("voices", [])) & mates), None)
    if staff is None:
        return None
    xs = [n["x"] for n in here]
    before = [n["x"] for n in notes if n["system"] == system and n["measure"] < measure]
    after = [n["x"] for n in notes if n["system"] == system and n["measure"] > measure]
    x0 = (max(before) + min(xs)) / 2 if before else staff["left"]
    x1 = (max(xs) + min(after)) / 2 if after else staff["right"]
    box: dict[str, Any] = {"system": system, "x0": round(x0, 1), "x1": round(x1, 1),
                           "y0": staff["top"], "y1": staff["bottom"]}
    try:
        shown = snippet.view(gray, placed, here, staff)
    except Exception:  # noqa: BLE001  the app pads the box itself without it
        shown = None
    if shown is not None:
        box["view"] = shown
    return box


def _bars(part: ET.Element) -> list[_Bar]:
    out = []
    divisions, fifths, beats = 1, 0, Fraction(1)
    for m in part.findall("measure"):
        a = merged_attributes(m)
        if a is not None:
            if a.findtext("divisions"):
                divisions = int(a.findtext("divisions"))
            if a.findtext("key/fifths"):
                fifths = int(a.findtext("key/fifths"))
            if a.findtext("time/beats") and a.findtext("time/beat-type"):
                try:
                    beats = Fraction(int(a.findtext("time/beats")), int(a.findtext("time/beat-type")))
                except ValueError:
                    pass
        out.append(_Bar(m, divisions, fifths, beats))
    return out


# A bar nobody flagged is offered for checking when a whole-bar reading fits the music
# around it this much better than the bar as read (see readings.score: up to about 3.5)
CLEAR_GAIN = 0.6


def _structural(score: ET.Element) -> dict[tuple[str, int], tuple[float, list[tuple[float, str, ET.Element]]]]:
    """(part id, bar) -> (as-read score, whole-bar readings best first), for sung parts."""
    from choirscan import readings as rd  # noqa: PLC0415
    from choirscan.staffmap import KEYBOARD_CODES  # noqa: PLC0415

    codes = {sp.get("id"): sp.findtext("part-abbreviation") or "" for sp in score.iter("score-part")}
    ids = [p.get("id") for p in score.findall("part")]
    sung = [i for i, pid in enumerate(ids) if codes.get(pid, "") not in KEYBOARD_CODES]
    parts, fifths = rd.bar_context(score)
    # Voices on one staff (hymn style, S+A or T+B) are next to each other and share a clef
    clefs = []
    for p in score.findall("part"):
        c = p.find("measure/attributes/clef")
        clefs.append((c.findtext("sign"), c.findtext("line"), c.findtext("clef-octave-change")) if c is not None else None)
    out = {}
    for k in sung:
        partners = [j for j in (k - 1, k + 1) if j in sung and clefs[j] == clefs[k]]
        for i, bar in enumerate(parts[k]):
            if not bar.sounding():
                continue
            others = [parts[j][i] for j in sung if j != k and i < len(parts[j])]
            mates = [parts[j][i] for j in partners if i < len(parts[j])]
            out[ids[k], i] = rd.readings(bar, others, fifths, mates)
    return out


def build(score: ET.Element, picks: dict, placed: dict[str, Any], gray: Any = None) -> dict[str, Any]:
    """picks: (part id, measure, onset in whole notes) -> NoteAnchor, from positions.build.
    gray: crop.png in grayscale, for the part of the page to show (snippet.view)."""
    result: dict[str, Any] = {"version": 1, "bars": []}
    try:
        whole = _structural(score)
    except Exception:  # noqa: BLE001  the per-note choices still work without these
        whole = {}
    for part in score.findall("part"):
        pid = part.get("id")
        bars = _bars(part)
        for index, bar in enumerate(bars):
            unsure = []
            for i, (onset, note, _) in enumerate(bar.notes):
                a = picks.get((pid, index, onset))
                if a is not None and a.confidence < UNSURE and note.find("rest") is None:
                    unsure.append((a.confidence, i, note, a))
            base, better = whole.get((pid, index), (0.0, []))
            better = [b for b in better if b[0] > base]
            clear = bool(better) and better[0][0] >= base + CLEAR_GAIN
            if not unsure and not clear:
                continue
            if not unsure:
                readings = [{"score": round(base, 3), "label": "As read", "xml": _xml(bar.el)}]
                seen = {readings[0]["xml"]}
                for sc, label, m in better:
                    xml = _xml(m)
                    if xml not in seen and len(readings) < MAX_READINGS:
                        seen.add(xml)
                        readings.append({"score": round(sc, 3), "label": label, "xml": xml})
                entry = {"part": pid, "measure": index, "conf": 0.5, "readings": readings}
                box = _box(placed, pid, index, gray)
                if box is not None:
                    entry["box"] = box
                result["bars"].append(entry)
                continue
            unsure.sort(key=lambda u: u[0])
            unsure = sorted(unsure[:MAX_NOTES], key=lambda u: u[1])
            per_note = [[(p, label, i, ch) for p, label, ch in _options(bar, note, a)] for _, i, note, a in unsure]
            # The bar must come out its proper length (a pickup or the last bar may be short: keep theirs)
            edge = index == 0 or index == len(bars) - 1
            target = bar.length if edge and bar.length != bar.beats else bar.beats
            as_read = math.prod(opts[0][0] for opts in per_note)
            found: list[tuple[float, list[str], list[tuple[int, dict]]]] = []
            for combo in itertools.product(*per_note):
                changes = [(i, ch) for _, _, i, ch in combo if ch]
                if not changes:
                    continue
                if _length(bar, changes) != target:
                    continue
                labels = [f"note {i + 1}: {label}" if len(bar.notes) > 1 else label for _, label, i, ch in combo if ch]
                found.append((math.prod(c[0] for c in combo), labels, changes))
            found.sort(key=lambda f: -f[0])
            readings = [{"score": round(as_read, 4), "label": "As read", "xml": _xml(bar.el)}]
            seen = {readings[0]["xml"]}
            # Whole-bar readings that fit the other voices better come first
            for sc, label, m in better[: MAX_READINGS - 1]:
                xml = _xml(m)
                if xml not in seen:
                    seen.add(xml)
                    readings.append({"score": round(sc, 3), "label": label, "xml": xml})
            for p, labels, changes in found:
                if len(readings) >= MAX_READINGS:
                    break
                xml = _xml(_apply(bar, changes))
                if xml in seen:
                    continue
                seen.add(xml)
                readings.append({"score": round(p, 4), "label": "; ".join(labels), "xml": xml})
                if len(readings) == MAX_READINGS:
                    break
            entry: dict[str, Any] = {
                "part": pid,
                "measure": index,
                "conf": round(min(u[0] for u in unsure), 3),
                "readings": readings,
            }
            box = _box(placed, pid, index, gray)
            if box is not None:
                entry["box"] = box
            result["bars"].append(entry)
    return result


def write(path: str, score: ET.Element, picks: dict, placed: dict[str, Any], gray: Any = None) -> int:
    """Writes candidates.json; returns the number of unsure bars."""
    result = build(score, picks, placed, gray)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f)
    return len(result["bars"])
