"""Multi-measure rests and bars split across a line break.

Multi-measure rests: a thick bar with a printed number ("6") over it stands for that many
bars of rest. homr reads the number itself and gets it wrong (Pietà's "6" came out as 10,
its "3" as 5), and when it reads a rest under it on the other staff of a grand staff the
multi-rest is chorded and homr writes it as one bar. Either way every later bar of that part
is out of step with the printed bar numbers and with the parts it is sung with. OCR reads the
number, so a rest-only bar with a number printed just above its staff becomes one
multi-measure rest of that many bars. Two other numbers sit there and are not counts: the
speed of a metronome mark ("Andante ♩ = 63", Joseph's Carol: its first bar of solo rest
became 63 bars) and the bar number printed over the clef at the start of a line (its "106"). homr can also read the thick bar as a few notes far
below the staff (Lamb of God's "2" bars came out as D2 and E2); a bar with a number over it
whose every note homr is unsure of is taken as the multi-measure rest too.

Split bars: a hymn line can end part way through a bar and finish it at the start of the next
line (Pietà's verse: three beats end one line, the last beat starts the next). homr reads
two short bars. When, in every part, the last bar of a line and the first bar of the next
add up to one bar, they are joined: the barline at the end of the line is dropped and the
line break marked as inside the bar (see JOINED), so bar counting goes on across it.
"""

from __future__ import annotations

import re
from fractions import Fraction
from typing import Any

from homr.transformer.vocabulary import EncodedSymbol

_NUMBER = re.compile(r"^\d{1,3}$")
_MULTI = re.compile(r"^rest_(\d+)m$")
UNSURE = 0.5  # homr's confidence below which a note is taken as misread ink

# Attribute set on a "newline" symbol that falls inside a bar (see join_split_bars)
JOINED = "choirscan_joined"


def rest_bars(rhythm: str) -> int:
    """Bars a multi-measure rest symbol ("rest_6m") covers; 1 for anything else."""
    m = _MULTI.match(rhythm)
    return max(int(m[1]), 1) if m else 1


def is_joined(symbol: Any) -> bool:
    return symbol.rhythm == "newline" and bool(getattr(symbol, JOINED, False))


def _is_bar_end(rhythm: str) -> bool:
    return "barline" in rhythm or "repeat" in rhythm


def _x(symbol: Any) -> float | None:
    c = getattr(symbol, "image_coordinates", None)
    return None if c is None else float(c[0])


def _bars(symbols: list[Any]) -> list[tuple[int, int]]:
    """(start, end) index ranges of the bars in one staff's symbols: barlines end a bar."""
    out, start = [], 0
    for i, s in enumerate(symbols):
        if _is_bar_end(s.rhythm):
            out.append((start, i))
            start = i + 1
    out.append((start, len(symbols)))
    return out


def _is_tempo_number(w: dict[str, Any], words: list[dict[str, Any]]) -> bool:
    """A number that is the speed of a metronome mark ("♩ = 63", "c. 72"): the word just
    before it on the same line is "=" (or ends with it) or "c."/"ca."."""
    top, bottom, left = float(w["top"]), float(w["bottom"]), float(w["left"])
    h = max(bottom - top, 1.0)
    for o in words:
        if o is w:
            continue
        ot, ob = float(o["top"]), float(o["bottom"])
        if min(bottom, ob) - max(top, ot) < 0.5 * min(h, max(ob - ot, 1.0)):
            continue  # not on the same line
        gap = left - float(o["right"])
        if not -0.5 * h <= gap <= 2 * h:
            continue  # not just before it
        text = str(o.get("text", "")).strip().lower()
        if text.endswith("=") or text in ("c.", "ca.", "c", "ca"):
            return True
    return False


def _number_over(words: list[dict[str, Any]], top: float, x0: float, x1: float,
                 used: set[int] | None = None) -> int | None:
    """A number printed just above the staff whose top line is at `top`, between x0 and x1
    (not the speed of a metronome mark printed there). Words whose index is in `used`
    (already given to a bar) are skipped; the one found is added."""
    best = None
    for i, w in enumerate(words):
        if used is not None and i in used:
            continue
        text = str(w.get("text", "")).strip()
        if not _NUMBER.match(text):
            continue
        if _is_tempo_number(w, words):
            continue
        h = max(float(w["bottom"]) - float(w["top"]), 1.0)
        cx = (float(w["left"]) + float(w["right"])) / 2
        # Over the staff: its bottom between ~3 heights above the top line and just under it
        if not (top - 3 * h <= float(w["bottom"]) <= top + 0.3 * h and x0 <= cx <= x1):
            continue
        n = int(text)
        if 2 <= n <= 200 and (best is None or float(w["bottom"]) > best[0]):
            best = (float(w["bottom"]), n, i)
    if best is None:
        return None
    if used is not None:
        used.add(best[2])
    return best[1]


def _first_sounding(body: list[Any]) -> int:
    return next((i for i, s in enumerate(body) if s.rhythm.startswith(("note", "rest", "measureRest"))), len(body))


def _is_line_start(symbol: Any) -> bool:
    return symbol.rhythm.startswith(("clef", "keySignature", "timeSignature"))


def fix_counts(symbols: list[Any], top: float, left: float, right: float, words: list[dict[str, Any]]) -> tuple[list[Any], int]:
    """One staff's symbols (a staff object: one 5-line staff or a grand staff), with each
    rest-only bar that has a number printed over it (or that homr read as a multi-rest)
    written as one multi-measure rest of the printed number of bars. Returns the symbols and
    how many bars were changed."""
    if not symbols:
        return symbols, 0
    bars = _bars(symbols)
    out: list[Any] = []
    changed = 0
    # One printed number counts one multi-rest: homr's positions are rough, so the bar after a
    # multi-rest (Pietà: a whole rest after the double bar) can reach under the same number
    used: set[int] = set()
    for b, (start, end) in enumerate(bars):
        body = symbols[start:end]
        sounding = [s for s in body if s.rhythm.startswith(("note", "rest", "measureRest"))]
        rests = [s for s in sounding if not s.rhythm.startswith("note")]
        multi = [s for s in rests if _MULTI.match(s.rhythm)]
        count = None
        # homr can read the thick bar of a multi-rest as notes far off the staff; it is
        # then unsure of every one of them
        unsure = bool(sounding) and all(float(getattr(s, "confidence", 1.0)) < UNSURE for s in sounding)
        if sounding and (len(rests) == len(sounding) or unsure):
            # The bar's horizontal range: from the barline before (or the staff's start) to the next
            xs = [x for x in (_x(s) for s in rests) if x is not None]
            x0 = _x(symbols[start - 1]) if start > 0 and _x(symbols[start - 1]) is not None else left
            # The bar starts after the clef, key and time signature at the start of a line: a
            # number over those is the bar number printed at the line's start, not a rest count
            head = [x for x in (_x(s) for s in body[: _first_sounding(body)] if _is_line_start(s)) if x is not None]
            if head:
                x0 = max(x0, max(head))
            x1 = _x(symbols[end]) if end < len(symbols) and _x(symbols[end]) is not None else right
            if xs:
                x0, x1 = min(x0, min(xs)), max(x1, max(xs))
            count = _number_over(words, top, x0, x1, used)
            if count is None and multi:
                # homr read a multi-rest, so its number is printed nearby; homr's barline
                # positions are rough, so look half a bar further each side
                half = (x1 - x0) / 2
                count = _number_over(words, top, x0 - half, x1 + half, used)
            if count is None and multi:
                count = rest_bars(multi[0].rhythm)
        if count is None or count < 2:
            out.extend(body)
        else:
            # Keep the clefs, keys and times of the bar; its rests become one multi-rest
            first = next(i for i, s in enumerate(body) if s in sounding)
            kept = [s for s in body[:first] if not s.rhythm.startswith("chord")]
            rest = EncodedSymbol(f"rest_{count}m", position=getattr(sounding[0], "position", "upper"))
            rest.image_coordinates = getattr(sounding[0], "image_coordinates", None)
            rest.coordinates = getattr(sounding[0], "coordinates", None)
            out.extend(kept)
            out.append(rest)
            out.extend(s for s in body[first:] if not s.rhythm.startswith(("note", "rest", "measureRest", "chord")))
            if not (len(multi) == 1 and len(rests) == 1 and rest_bars(multi[0].rhythm) == count):
                changed += 1
        if end < len(symbols):
            out.append(symbols[end])
    return out, changed


# --- split bars ----------------------------------------------------------------------------


FULL = Fraction(-1)  # a bar rest: fills whatever the bar is


def _length(body: list[Any], bar: Fraction | None = None) -> Fraction | None:
    """How long a bar's notes last (whole notes), the longest voice slot; FULL for a bar of
    rests that fills the bar (bar rest, multi-rest, or rests at least `bar` long); None for no
    notes or rests at all."""
    times: dict[str, Fraction] = {}
    notes = False
    for s in body:
        r = s.rhythm
        if r.startswith("measureRest") or _MULTI.match(r):
            return FULL
        if r.startswith(("note", "rest")):
            notes = notes or r.startswith("note")
            pos = getattr(s, "position", "upper")
            try:
                d = Fraction(s.get_duration().fraction)
            except Exception:  # noqa: BLE001
                return None
            times[pos] = times.get(pos, Fraction(0)) + d
    if not times:
        return None
    n = max(times.values())
    if not notes and bar is not None and n >= bar:
        return FULL
    return n


def _bar_length(symbols: list[Any]) -> Fraction | None:
    """The usual bar length of a part: its most common full bar length."""
    counts: dict[Fraction, int] = {}
    for start, end in _bars(symbols):
        n = _length([s for s in symbols[start:end] if s.rhythm != "newline"])
        if n is not None and n > 0:
            counts[n] = counts.get(n, 0) + 1
    return max(counts, key=lambda k: counts[k]) if counts else None


def _edges(symbols: list[Any], line: int) -> tuple[int, list[Any], list[Any]] | None:
    """For the line break after line `line` (0-based) of a part: the index of the barline that
    ends that line, the last bar's symbols before it and the first bar's symbols after the
    break. None if the line doesn't end with a plain barline."""
    breaks = [i for i, s in enumerate(symbols) if s.rhythm == "newline"]
    if line >= len(breaks):
        return None
    nl = breaks[line]
    j = nl - 1
    if j < 0 or symbols[j].rhythm != "barline":
        return None
    i = j - 1
    while i >= 0 and not _is_bar_end(symbols[i].rhythm) and symbols[i].rhythm != "newline":
        i -= 1
    last = symbols[i + 1:j]
    k = nl + 1
    while k < len(symbols) and not _is_bar_end(symbols[k].rhythm) and symbols[k].rhythm != "newline":
        k += 1
    if k >= len(symbols) or not _is_bar_end(symbols[k].rhythm):
        return None
    first = symbols[nl + 1:k]
    return j, last, first


def join_split_bars(voices: list[list[Any]]) -> int:
    """Joins, in every part, the last bar of a line with the first bar of the next where in
    each part that has notes there the two add up to one bar (and neither is a whole bar).
    Changes `voices` in place; returns how many line breaks were joined."""
    if not voices:
        return 0
    lines = min(sum(1 for s in v if s.rhythm == "newline") for v in voices)
    lengths = [_bar_length(v) for v in voices]
    joins = []
    for line in range(lines - 1):
        ok, sounding = True, 0
        for v, bar in zip(voices, lengths):
            e = _edges(v, line)
            if e is None:
                ok = False
                break
            _, last, first = e
            a, b = _length(last, bar), _length(first, bar)
            if a == FULL and b == FULL:
                continue  # a part that rests in both bars
            if a is None or b is None or bar is None or FULL in (a, b) or not (0 < a < bar and 0 < b < bar and a + b == bar):
                ok = False
                break
            sounding += 1
        if ok and sounding:
            joins.append(line)
    for line in reversed(joins):
        for v, bar in zip(voices, lengths):
            e = _edges(v, line)
            assert e is not None
            j, last, first = e
            nl = j + 1
            setattr(v[nl], JOINED, True)
            if _length(first, bar) == FULL:
                # A resting part: its first bar rest goes, the last one covers the joined bar
                keep = [s for s in first if not s.rhythm.startswith(("measureRest", "rest", "chord"))]
                v[nl + 1:nl + 1 + len(first)] = keep
            del v[j]
    return len(joins)


def rests_like(symbols: list[Any], grand: bool) -> list[Any]:
    """Rests for a staff that isn't printed in a system: a bar rest for each bar of another
    staff of the system (`symbols`), and a multi-rest of the same length for each of its
    multi-rests, so the part keeps step with the others."""
    from homr import staff_parsing  # noqa: PLC0415

    out = staff_parsing._measure_rests_like(symbols, grand)
    counts = []
    for start, end in _bars(symbols):
        body = symbols[start:end]
        if any(s.rhythm.startswith(("note", "rest")) for s in body):
            multi = [rest_bars(s.rhythm) for s in body if _MULTI.match(s.rhythm)]
            counts.append(multi[0] if multi else 1)
    result: list[Any] = []
    bar = -1
    in_bar = False
    skip_chord = False
    for s in out:
        if s.rhythm == "measureRest":
            if not in_bar:
                bar += 1
                in_bar = True
                n = counts[bar] if bar < len(counts) else 1
                if n > 1:
                    result.append(EncodedSymbol(f"rest_{n}m", position="upper"))
                    skip_chord = True
                    continue
                skip_chord = False
            elif skip_chord:
                continue
            result.append(s)
        elif s.rhythm == "chord" and skip_chord:
            continue
        else:
            if _is_bar_end(s.rhythm):
                in_bar = False
            result.append(s)
    return result
