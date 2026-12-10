"""Ties homr missed, found from the words.

The transformer misses many ties, above all the short syncopated ones ("fright - ful__":
a sixteenth tied over to a quarter of the same pitch). The singer then hears the note
struck twice. On a sung line the words tell a tie from a repeated note: a repeated note
gets its own syllable, a tied note gets none.

Lyrics are read by OCR and placed by position, so they are not exact enough on their own:
only the syncopation that holds over the beat counts. In a part that has words, a
sixteenth with a syllable followed straight away (same bar or the next) by a longer note
of the same pitch that starts on the beat and has no syllable is taken as tied. A part
without words (a piano) is left as read.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET


def _pitch(note: ET.Element) -> tuple[str, str, str] | None:
    p = note.find("pitch")
    if p is None:
        return None
    return p.findtext("step", ""), p.findtext("alter", "0") or "0", p.findtext("octave", "")


def _ties(note: ET.Element) -> set[str]:
    return {t.get("type", "") for t in note.findall("tie")}


def _add(note: ET.Element, kind: str) -> None:
    tie = ET.Element("tie", type=kind)
    d = note.find("duration")
    note.insert(list(note).index(d) + 1 if d is not None else 0, tie)
    notations = note.find("notations")
    if notations is None:
        notations = ET.Element("notations")
        lyric = note.find("lyric")
        note.insert(list(note).index(lyric) if lyric is not None else len(note), notations)
    notations.insert(0, ET.Element("tied", type=kind))


def tie_unsung(score: ET.Element) -> int:
    """Ties repeated notes that the words say are held; returns how many."""
    added = 0
    for part in score.findall("part"):
        notes: list[tuple[ET.Element, int, int]] = []  # note, onset in its bar, divisions
        divisions = 1
        for m in part.findall("measure"):
            for a in m.findall("attributes"):
                divisions = int(a.findtext("divisions") or divisions)
            t = 0
            for el in m:
                if el.tag == "backup":
                    t -= int(el.findtext("duration") or 0)
                elif el.tag == "forward":
                    t += int(el.findtext("duration") or 0)
                elif el.tag == "note" and el.find("chord") is None and el.find("grace") is None:
                    notes.append((el, t, divisions))
                    t += int(el.findtext("duration") or 0)
        sung = [n for n, _, _ in notes if n.find("pitch") is not None]
        if not sung or sum(1 for n in sung if n.find("lyric") is not None) < len(sung) / 3:
            continue  # no words read for this part: nothing to go by
        for (a, _, _), (b, onset, div) in zip(notes, notes[1:]):
            pa = _pitch(a)
            if pa is None or pa != _pitch(b) or "start" in _ties(a) or "stop" in _ties(b):
                continue
            if a.findtext("type") != "16th" or a.find("dot") is not None or a.find("time-modification") is not None:
                continue
            if int(b.findtext("duration") or 0) <= int(a.findtext("duration") or 0) or onset % div != 0:
                continue
            if a.find("lyric") is None or b.find("lyric") is not None:
                continue
            _add(a, "start")
            _add(b, "stop")
            added += 1
    return added
