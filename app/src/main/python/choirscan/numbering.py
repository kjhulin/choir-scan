"""The printed number of the first bar read, so the app can show the score's own bar numbers.

- Bar numbers printed at the start of a line of music (the "5" over the second line of
  Let It Snow) give it directly: that line's first bar minus the bars before it. This also
  numbers a section highlighted from the middle of a piece.
- A hymnal's song number ("313" beside the title, with "Refrain" or a part name under it, or
  "242 SING OF MARY" with the title right after it) is no bar number: numbers on a line of words
  or with words between them and the staff are skipped.
- When the reading starts the piece (its time signature is printed there), its first bar is
  bar 1, or bar 0 when it is a pickup, whatever is printed: a number that says otherwise is a song
  or page number, or a label like "4a" (the second time through a repeated bar) misread as "41".
- Otherwise a first bar shorter than the time signature is a pickup: bar 0, not bar 1.
- Otherwise the first bar is bar 1.

full.musicxml gets those numbers, with the pickup marked implicit as MusicXML does.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from fractions import Fraction
from typing import Any

_NUMBER = re.compile(r"^\d{1,4}$")


def _bar_length(measure: ET.Element, divisions: int) -> Fraction:
    t = best = 0
    for el in measure:
        if el.tag == "backup":
            t -= int(el.findtext("duration") or 0)
        elif el.tag == "forward":
            t += int(el.findtext("duration") or 0)
        elif el.tag == "note" and el.find("chord") is None and el.find("grace") is None:
            t += int(el.findtext("duration") or 0)
        best = max(best, t)
    return Fraction(best, divisions * 4)


def is_pickup(score: ET.Element) -> bool:
    """The first bar is shorter than its time signature in every part."""
    lengths = []
    nominal = None
    for part in score.findall("part"):
        first = part.find("measure")
        if first is None:
            continue
        divisions, nom = 1, None
        for a in first.findall("attributes"):
            divisions = int(a.findtext("divisions") or divisions)
            if a.find("time") is not None:
                try:
                    nom = Fraction(int(a.findtext("time/beats")), int(a.findtext("time/beat-type")))
                except (TypeError, ValueError):
                    pass
        if nom is None:
            return False
        nominal = nom
        lengths.append(_bar_length(first, divisions))
    return bool(lengths) and nominal is not None and all(0 < x < nominal for x in lengths)


def _letters(w: dict[str, Any]) -> int:
    return sum(c.isalpha() for c in str(w.get("text", "")))


def _title_word(w: dict[str, Any]) -> bool:
    """A word that can start a title: not a tempo word or an abbreviation (rit., cresc.) beside a bar number."""
    from choirscan import tempo  # noqa: PLC0415

    text = str(w.get("text", "")).strip()
    if _letters(w) < 3 or text.endswith("."):
        return False
    norm = tempo._norm(text)
    return norm not in tempo.TERMS and norm != "tempo" and not any(p.match(text) for p, _, _ in tempo.CHANGES)


def _heading_number(num: dict[str, Any], words: list[dict[str, Any]], left: float, width: float, top: float) -> bool:
    """A number that belongs to the page's heading, not the music: the song number in a hymnal.

    It sits on one line with the title (words as tall as it, towards the middle of the page), or
    has words between it and the staff ("Refrain", "Descant", a tempo), while a bar number sits
    right on the staff."""
    nl, nt, nr, nb = (float(num[k]) for k in ("left", "top", "right", "bottom"))
    nh = max(nb - nt, 1.0)
    for w in words:
        if w is num or _letters(w) < 2:
            continue
        wl, wt, wr, wb = (float(w[k]) for k in ("left", "top", "right", "bottom"))
        wh = max(wb - wt, 1.0)
        overlap = min(nb, wb) - max(nt, wt)
        if overlap > 0.5 * min(nh, wh) and wh >= 0.8 * nh and (wl + wr) / 2 > left + 0.3 * width:
            return True  # beside the title
        if overlap > 0.5 * min(nh, wh) and wh >= 0.5 * nh and nr - 0.2 * nh <= wl <= nr + 2 * nh and _title_word(w):
            return True  # the title right after it: "242 SING OF MARY"
        if wt >= nb - 0.2 * nh and wb <= top + 0.1 * nh and wr > nl - 0.05 * width and wl < nr + 0.1 * width:
            return True  # words under it, above the staff
    return False


def starts_piece(score: ET.Element) -> bool:
    """The first bar has a printed time signature (homr marks one it made up as guessed)."""
    for part in score.findall("part"):
        first = part.find("measure")
        if first is None:
            continue
        for t in first.iter("time"):
            if t.get("guessed") != "yes":
                return True
    return False


def printed_offset(rec: Any, words: list[dict[str, Any]], opening: bool = False) -> int | None:
    """The number printed for bar 0 of the reading, from bar numbers at the start of lines.

    [opening]: the reading starts the piece, so a number over its first line is 0 or 1 at most."""
    starts = rec.system_starts
    by_system: dict[int, list[Any]] = {}
    for b in rec.staffs:
        if 0 <= b.system < len(starts):
            by_system.setdefault(b.system, []).append(b)
    # The first line with a number wins: a bar misread later on (two bars read as one) shifts
    # the numbers after it, never the ones before
    for s in sorted(by_system):
        boxes = by_system[s]
        top = min(b.top for b in boxes)
        first = min(boxes, key=lambda b: b.top)
        left, right = min(b.left for b in boxes), max(b.right for b in boxes)
        staff = (first.bottom - first.top) / max(first.staves, 1)
        width = right - left
        found = set()
        for w in words:
            text = str(w.get("text", "")).strip()
            if not _NUMBER.match(text):
                continue
            wl, wr, wb = float(w["left"]), float(w["right"]), float(w["bottom"])
            # Just above the top staff, at its left end
            if wr < left - 0.04 * width or wl > left + 0.06 * width:
                continue
            if not top - 2 * staff <= wb <= top + 0.2 * staff:
                continue
            if _heading_number(w, words, left, width, top):
                continue
            offset = int(text) - starts[s]
            if offset < 0 or (opening and offset > 1):
                continue  # not this line's bar number: a song number, or a "4a"/"8a" label read as "41"
            found.add(offset)
        if len(found) == 1:
            return found.pop()
    return None


def number_bars(score: ET.Element, rec: Any, words: list[dict[str, Any]]) -> int:
    """Numbers the bars of full.musicxml as printed; returns the number of the first bar."""
    pickup = is_pickup(score)
    opening = starts_piece(score)
    first = printed_offset(rec, words, opening)
    if first is None or (opening and pickup):
        # A pickup that opens the piece is always bar 0, so every score numbers it the same way
        first = 0 if pickup else 1
    for part in score.findall("part"):
        for k, m in enumerate(part.findall("measure")):
            m.set("number", str(first + k))
            if k == 0 and pickup:
                m.set("implicit", "yes")
    return first
