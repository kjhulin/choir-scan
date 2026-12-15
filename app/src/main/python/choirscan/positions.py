"""Where each note of the per-voice score sits on the scanned image, for the player's highlight.

Writes positions.json next to full.musicxml:
    {"image": [w, h],
     "staffs": [{"system", "top", "bottom", "left", "right", "staves", "voices": [part ids]}],
     "notes": {"P1": [{"measure": 0, "onset": 0.0, "x": 312.5, "y": 140.2, "system": 0, "conf": 0.98}, ...]}}
measure is 0-based in full.musicxml; onset is in quarter notes from the start of the bar.
x, y are pixels in crop.png. conf is how sure homr was of the note (0-1); the app flags bars
with unsure notes for checking. Notes homr gave no position for are left out.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from fractions import Fraction
from typing import Any

from choirscan.pipeline import NoteAnchor, Recognition
from choirscan.voices import VoicePart, is_keyboard, merged_attributes


def _onsets(part: ET.Element) -> list[tuple[int, Fraction]]:
    """(measure, onset in whole notes) of each sounding note of a part, in time order.
    Follows <backup> and <forward>, so a keyboard part's inner voices count too."""
    out = []
    divisions = 1
    for m_index, m in enumerate(part.findall("measure")):
        a = merged_attributes(m)
        if a is not None and a.findtext("divisions"):
            divisions = int(a.findtext("divisions"))
        t = 0
        seen: set[int] = set()
        bar: list[int] = []
        for el in m:
            if el.tag == "backup":
                t -= int(el.findtext("duration", "0"))
            elif el.tag == "forward":
                t += int(el.findtext("duration", "0"))
            elif el.tag == "note":
                if el.find("chord") is not None or el.find("grace") is not None or el.find("cue") is not None:
                    continue
                if el.find("rest") is None and t not in seen:
                    seen.add(t)
                    bar.append(t)
                t += int(el.findtext("duration", "0"))
        out.extend((m_index, Fraction(t, divisions * 4)) for t in sorted(bar))
    return out


def build(
    score: ET.Element, rec: Recognition, voices: list[VoicePart], picks: dict | None = None
) -> dict[str, Any]:
    """picks, if given, gets the anchor of every placed sung note: (part id, measure, onset) -> NoteAnchor."""
    parts = score.findall("part")
    starts = rec.system_starts
    result: dict[str, Any] = {"image": list(rec.image_size), "staffs": [], "notes": {}}
    for box in rec.staffs:
        voice_idx = [
            k for k, v in enumerate(voices) if k < len(parts) and box.slot >= 0 and v.slots[box.system] == box.slot
        ]
        result["staffs"].append(
            {
                "system": box.system,
                "top": round(box.top, 1),
                "bottom": round(box.bottom, 1),
                "left": round(box.left, 1),
                "right": round(box.right, 1),
                "staves": box.staves,
                "voices": [parts[k].get("id") for k in voice_idx],
            }
        )
        if not voice_idx:
            continue
        first = starts[box.system]
        size = max((x.count for x in rec.spans[box.system].values()), default=0)
        anchors = [a for a in rec.anchors if a.system == box.system and a.part == box.slot]
        by_beat: dict[tuple[int, Fraction], list[NoteAnchor]] = {}
        for a in anchors:
            g = rec.global_measure(box.slot, box.system, a.measure)
            if g is not None:
                by_beat.setdefault((g, a.onset), []).append(a)
        bases = list(dict.fromkeys(voices[k].base for k in voice_idx))
        for sub, k in enumerate(voice_idx):
            # Singers sharing the staff go top to bottom; sub-parts of one singer alone on it too
            rank = bases.index(voices[k].base) if len(bases) > 1 else sub
            pid = parts[k].get("id")
            notes = result["notes"].setdefault(pid, [])
            for measure, onset in _onsets(parts[k]):
                # (the bar after the system too: a bar split over the line break starts here)
                if not first <= measure <= first + size:
                    continue
                hits = sorted(by_beat.get((measure, onset), []), key=lambda a: a.y)
                code = voices[k].code
                if is_keyboard(code) and box.staves == 2:
                    # A hand's notes are on its own staff of the grand staff
                    upper = code.endswith("R")
                    hits = [a for a in hits if a.position.startswith("upper") == upper]
                    if hits:
                        pick = hits[0]
                        notes.append(
                            {
                                "measure": measure,
                                "onset": float(onset * 4),
                                "x": round(pick.x, 1),
                                "y": round(pick.y, 1),
                                "system": box.system,
                            }
                        )
                    continue
                if not hits:
                    continue
                # Upper voices take the higher notehead when voices share a staff
                pick = hits[min(rank, len(hits) - 1)] if len(voice_idx) > 1 else hits[0]
                if picks is not None:
                    picks[(pid, measure, onset)] = pick
                notes.append(
                    {
                        "measure": measure,
                        "onset": float(onset * 4),
                        "x": round(pick.x, 1),
                        "y": round(pick.y, 1),
                        "system": box.system,
                        "conf": round(pick.confidence, 3),
                    }
                )
    for pid in result["notes"]:
        result["notes"][pid].sort(key=lambda n: (n["measure"], n["onset"]))
    return result


def write(
    path: str, score: ET.Element, rec: Recognition, voices: list[VoicePart], picks: dict | None = None
) -> dict[str, Any]:
    result = build(score, rec, voices, picks)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f)
    return result
