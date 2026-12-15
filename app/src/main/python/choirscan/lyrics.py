"""Attaches lyrics found by on-device OCR to the recognised notes.

homr reads no lyrics, so the app runs a text recogniser (ML Kit on the phone)
over the same image and passes in each word with its box. Words are sorted
to the staff above them, split into lines (verses), broken into syllables,
and matched to the beats of that staff left to right by x position.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Any

from choirscan.pipeline import NoteAnchor, Recognition, StaffBox
from choirscan.cue import LENGTH as CUE_LENGTH
from choirscan.cue import ONSET as CUE_ONSET
from choirscan.voices import VoicePart, is_keyboard, note_at

NOT_LYRICS = re.compile(
    r"^(p+|m?p|m?f|f+|s?fz|fp|sf|cresc\.?|dim\.?|decresc\.?|rit\.?|ritard\.?|rall\.?|tempo|poco|molto|"
    r"sopranos?|altos?|tenors?|bass|basses|baritones?|s\.?|a\.|t\.?|b\.?|tutti|solo|unis\.?|div\.?|\d+\.?|[\W_]+|"
    r"chorus\*?|refrain\*?|coda)$",
    re.IGNORECASE,
)


# Text printed on the page that is never sung: copyright and publisher lines, credits,
# purchase/licence stamps, web addresses. Under the last staff of a page these come right
# after the lyrics, so a line with any of them ends the lyrics under that staff.
PAGE_TEXT = re.compile(
    r"©|\(c\)|copyright|rights reserved|all rights|photocopy|printed in|engraved|"
    r"\barr(anged|angement|\.)|\b(edited|music|words|lyrics|text|translated|transcribed) by\b|"
    r"\border\s*#?\s*\d|supplier|purchased|licen[cs]ed|copies|"
    r"www\.|https?:|\.com\b|\.org\b|@|\b\d{4,}\b",
    re.IGNORECASE,
)
# A footnote: a line opening with its mark ("*Accompaniment to be played ...", "† Die ...")
FOOTNOTE = re.compile(r"^[*†‡]")
# A chord symbol over a staff (guitar chords): C, Gm, D7, Cm6, A°, F#m7, Bb/D
CHORD = re.compile(r"^[A-G][b#♭♯]?(m|maj|min|dim|aug|sus|add|°|ø|\+)?[\d⁰¹²³⁴⁵⁶⁷⁸⁹]*(/[A-G][b#♭♯]?)?$")
# The same as a text recogniser reads it off a photo: "Bm" comes back as "Bn", "Brn" or "Bım"
CHORD_READ = re.compile(r"^[A-G][b#♭♯]?(m|n|rn|ım|im|maj|min|dim|aug|sus|add|°|ø|\+)?[\d⁰¹²³⁴⁵⁶⁷⁸⁹]*(/[A-G][b#♭♯]?)?$")


# "1." (read "1," off a photo) before the first word of a verse line; "1,2." or "1, 2." for a
# line sung in more than one verse
VERSE_PREFIX = re.compile(r"^\d{1,2}(?:\s*[,&]\s*\d{1,2})*[.,]\s*")
VERSE_MARK = re.compile(r"^(\d{1,2}(?:\s*[,&]\s*\d{1,2})*)[.,]")


def _verse_numbers(text: str) -> list[int]:
    m = VERSE_MARK.match(text.strip())
    return [int(n) for n in re.findall(r"\d{1,2}", m.group(1))] if m else []


@dataclass
class Word:
    text: str
    left: float
    top: float
    right: float
    bottom: float
    # The word as the recogniser boxed it, when this copy was levelled for a tilted photo
    # (see _level); the image is looked at with these coordinates.
    orig: "Word | None" = None

    @property
    def cx(self) -> float:
        return (self.left + self.right) / 2

    @property
    def cy(self) -> float:
        return (self.top + self.bottom) / 2

    @property
    def height(self) -> float:
        return self.bottom - self.top


@dataclass
class Syllable:
    text: str
    x: float
    syllabic: str  # single, begin, middle, end


def _box_for(word: Word, boxes: list[StaffBox]) -> StaffBox | None:
    candidates = [
        b for b in boxes if b.left - 0.05 * (b.right - b.left) <= word.cx <= b.right + 0.05 * (b.right - b.left)
    ]
    above = [b for b in candidates if b.top < word.cy]
    if not above:
        return None
    box = max(above, key=lambda b: b.top)
    staff_height = (box.bottom - box.top) / (2.6 if box.staves == 2 else 1)
    if box.staves == 1 and word.cy <= box.bottom:
        return None  # inside the staff lines: dynamics, fingering, noise
    if word.cy > box.bottom + 3.0 * staff_height:
        return None  # far below: footer or text under the music
    return box


def _sung(word: Word) -> bool:
    text = word.text.strip()
    return bool(VERSE_MARK.match(text)) or not NOT_LYRICS.match(text)


def _staff_height(box: StaffBox) -> float:
    return (box.bottom - box.top) / (2.6 if box.staves == 2 else 1)


def _is_page_text(line: list[Word]) -> bool:
    text = " ".join(w.text.strip() for w in line)
    return bool(PAGE_TEXT.search(text) or FOOTNOTE.match(text))


def _is_chords(line: list[Word]) -> bool:
    tokens = [w.text.strip() for w in line if w.text.strip()]
    chords = [t for t in tokens if CHORD.match(t)]
    # "A" alone is also a sung word; a line of chords has at least one that isn't a bare letter
    if len(tokens) >= 2 and len(chords) >= 0.75 * len(tokens) and any(len(t) > 1 for t in chords):
        return True
    # On a photo the recogniser misreads some ("Bn"), and a short line may hold only bare
    # letters ("G  C"); sung words this short and all capitals don't fill a line.
    # Section labels ("Chorus*") and marks printed on the same level don't count either way.
    tokens = [t for t in tokens if not NOT_LYRICS.match(t)]
    read = [t for t in tokens if CHORD_READ.match(t)]
    return len(tokens) >= 2 and len(read) >= 0.75 * len(tokens)


def _in_lyric_band(box: StaffBox, words: list[Word], next_top: float | None = None) -> list[Word]:
    """The sung words among the text `_box_for` gave a staff: the lines in the band right under it.

    Lyrics hang directly under their staff, verse under verse. Other text can reach the same
    space: a copyright line, credits or a purchase stamp under the last staff of a page, a
    footnote, or guitar chords printed over the next staff. A line counts when it starts within
    about one staff height of the staff, or runs on from a lyric line just above it (more
    verses). Page text (copyright, credits, web addresses, footnotes) ends the lyrics under this
    staff: nothing printed below it is sung here. With next_top (the top of the next staff
    down in the same system), every line between the two staves is this staff's: a hymn's
    lyrics sit midway between its treble and bass staff, further down than one staff height.
    """
    staff_h = _staff_height(box)
    heights = sorted(w.height for w in words if _sung(w)) or sorted(w.height for w in words)
    word_h = heights[len(heights) // 2]
    kept: list[Word] = []
    last_bottom: float | None = None  # bottom of the lowest lyric line taken so far
    for line in _lines(words):
        top = min(w.top for w in line)
        bottom = max(w.bottom for w in line)
        if _is_page_text(line):
            break
        # "a" is sung, except in "a tempo"
        sung = [
            w for k, w in enumerate(line)
            if _sung(w) and not (
                w.text.strip().lower() == "a" and k + 1 < len(line) and line[k + 1].text.strip().lower().startswith("tempo")
            )
        ]
        if not sung or _is_chords(line):
            continue
        if box.staves == 2 and (top + bottom) / 2 <= box.bottom:
            kept += sung  # between the two staves of a grand staff
            continue
        if next_top is not None and bottom <= next_top and last_bottom is None and top - box.bottom <= 0.5 * (next_top - box.bottom):
            kept += sung  # between this staff and the next one of its system
            last_bottom = bottom
            continue
        near = top - box.bottom <= 1.3 * staff_h
        runs_on = last_bottom is not None and top - last_bottom <= 1.0 * word_h
        if not (near or runs_on):
            continue
        kept += sung
        last_bottom = bottom if last_bottom is None else max(last_bottom, bottom)
    return kept


def _lines(words: list[Word]) -> list[list[Word]]:
    if not words:
        return []
    """Words in text lines, top to bottom, each line left to right.

    A line is followed word by word from the left: a word joins the line whose last word ends
    before it and sits at nearly the same height. Comparing with the neighbour rather than with
    the line's average keeps a line together on a tilted or curved photo, where its right end
    can be a whole word height above its left end (and level with the next line's start).
    """
    heights = sorted(w.height for w in words)
    gap = 0.6 * heights[len(heights) // 2]
    lines: list[list[Word]] = []
    for w in sorted(words, key=lambda w: (w.left, w.cy)):
        best, best_dy = None, gap
        for line in lines:
            last = line[-1]
            if last.right > w.left + 0.5 * min(last.height, w.height):
                continue  # overlaps: a word of another line
            dy = abs(last.cy - w.cy)
            if dy <= best_dy:
                best, best_dy = line, dy
        if best is None:
            lines.append([w])
        else:
            best.append(w)
    return sorted(lines, key=lambda line: sum(w.cy for w in line) / len(line))


def _numbered_lines(words: list[Word]) -> list[tuple[list[int], list[Word]]]:
    """Lines of lyrics under one staff, each with the verse numbers it is sung in.

    A printed number ("1.", "2.The") wins. Otherwise lines are numbered top to bottom,
    skipping stray short lines (a dynamic or a word the OCR split off a line) so they
    don't shift every verse below them. A refrain printed once beside the verses is sung
    in all of them, so it gets every verse number and doesn't take one of its own.
    """
    lines = _lines(words)
    if not lines:
        return []
    heights = sorted(w.height for w in words)
    lines, shared = _split_refrain(lines, heights[len(heights) // 2])
    if not shared:
        lines = _join_steps(lines, heights[len(heights) // 2])
    verses = _verse_lines(lines)
    numbers = sorted({n for ns, _ in verses for n in ns}) or [1]
    result = list(verses)
    result += [(numbers, line) for line in _lines(shared)]
    return result


def _join_steps(lines: list[list[Word]], height: float) -> list[list[Word]]:
    """One verse whose line steps down or up part way along the staff is still one line.

    Engravers drop a lyric line under a low note and keep it there to the end of the system
    ("-nom - men;" then, lower, "Die Für-sten stehn auch"), or end a word carried over from
    the line before a little higher ("- ste;" then "Er hilft aus Noth"). When no two lines
    under a staff reach over each other horizontally and none but the first carries a verse
    number, there is only one verse here: the pieces are joined left to right. A short piece
    (one word) joins only if it sits beside the line, not over or under it, and close to its
    height; otherwise it stays apart (a dynamic or a misread mark, dropped later).
    """
    longest = max((len(line) for line in lines), default=0)
    real = [line for line in lines if len(line) >= max(2, 0.3 * longest)]
    if not real:
        return lines
    margin = 0.5 * height

    def span(line: list[Word]) -> tuple[float, float]:
        return min(w.left for w in line), max(w.right for w in line)

    def apart(a: tuple[float, float], b: tuple[float, float]) -> bool:
        return a[1] - margin <= b[0] or b[1] - margin <= a[0]

    spans = sorted((span(line), k) for k, line in enumerate(real))
    for (a, _), (b, _) in zip(spans, spans[1:]):
        if not apart(a, b):
            return lines  # two lines one above the other: verses
    pieces = list(real)
    rest = []
    for line in lines:
        if any(line is r for r in real):
            continue
        sp = span(line)
        cy = sum(w.cy for w in line) / len(line)
        nearest = min(real, key=lambda r: min(abs(sp[0] - span(r)[1]), abs(span(r)[0] - sp[1])))
        level = sum(w.cy for w in nearest) / len(nearest)
        if all(apart(sp, span(r)) for r in real) and abs(cy - level) <= 1.5 * height:
            pieces.append(line)
        else:
            rest.append(line)
    if len(pieces) < 2:
        return lines
    pieces.sort(key=lambda line: span(line)[0])
    if any(VERSE_MARK.match(line[0].text.strip()) for line in pieces[1:]):
        return lines
    return [[w for line in pieces for w in line]] + rest


def _verse_lines(lines: list[list[Word]]) -> list[tuple[list[int], list[Word]]]:
    lines = [line for line in lines if line]
    if not lines:
        return []
    explicit: list[int | None] = []
    also: list[list[int]] = []  # further verses a line is marked for ("1,2.")
    cleaned: list[list[Word]] = []
    for line in lines:
        number = None
        more: list[int] = []
        kept = []
        # "1," "2." read as two words: one mark for verses 1 and 2
        joined: list[Word] = []
        for w in line:
            if joined and re.fullmatch(r"\d{1,2},", joined[-1].text.strip()) and VERSE_MARK.match(w.text.strip()):
                a = joined.pop()
                w = Word(a.text.strip() + w.text.strip(), a.left, min(a.top, w.top), w.right, max(a.bottom, w.bottom),
                         orig=w.orig)
            joined.append(w)
        for w in joined:
            marked = _verse_numbers(w.text)
            if marked and number is None:
                number, more = marked[0], marked[1:]
            if VERSE_PREFIX.sub("", w.text.strip()):
                kept.append(w)
        explicit.append(number)
        also.append(more)
        cleaned.append(kept)
    longest = max(len(line) for line in cleaned)
    result: list[tuple[list[int], list[Word]]] = []
    next_number = 1
    used: set[int] = set()
    for number, more, line in zip(explicit, also, cleaned):
        if not line:
            continue
        if number is None and len(line) < max(2, 0.3 * longest):
            continue
        if number is None:
            while next_number in used:
                next_number += 1
            number = next_number
        used.update([number, *more])
        next_number = max(next_number, number + 1, *(n + 1 for n in more))
        result.append(([number, *more], line))
    return result


def _split_refrain(lines: list[list[Word]], height: float) -> tuple[list[list[Word]], list[Word]]:
    """Takes out words sung by every verse: a refrain printed once beside a stack of verses.

    In a hymn like "The First Nowell" the verses are stacked under the staff and the refrain
    ("No-ell, No-ell ... Born is the King of Is-ra-el") is printed once, on the level of one
    of the verse lines or between two of them. A word is part of such a refrain when no other
    line of text reaches it horizontally, while somewhere else under the staff two or more
    lines do overlap (otherwise it's just one verse running on). Returns the remaining lines
    and the shared words.
    """
    margin = 0.5 * height
    # Stray short lines (OCR noise, a dynamic) don't count as verses here
    longest = max(len(line) for line in lines)
    real = [len(line) >= max(2, 0.3 * longest) for line in lines]
    spans = [(min(w.left for w in line), max(w.right for w in line)) for line in lines]

    def overlap(a: tuple[float, float], b: tuple[float, float]) -> bool:
        return a[0] < b[1] - margin and b[0] < a[1] - margin

    if not any(
        real[i] and real[j] and overlap(spans[i], spans[j]) for i in range(len(spans)) for j in range(i + 1, len(spans))
    ):
        return lines, []
    kept: list[list[Word]] = []
    shared: list[Word] = []
    for i, line in enumerate(lines):
        if not real[i]:
            kept.append(line)
            continue
        rest, alone = [], []
        for w in line:
            if VERSE_MARK.match(w.text.strip()):
                rest.append(w)
                continue
            covered = any(
                real[j] and spans[j][0] - margin <= w.cx <= spans[j][1] + margin for j in range(len(lines)) if j != i
            )
            (rest if covered else alone).append(w)
        # One word past the end of the other verses is this verse running a little longer (or
        # the recogniser missing the other verse's last word), not a refrain
        if len(alone) < 2:
            rest, alone = line, []
        shared += alone
        kept.append(rest)
    return kept, shared


def _hyphen_between(gray: Any, a: Word, b: Word) -> bool:
    """Looks at the image between two words of a lyric line for a printed hyphen.

    Text recognisers often drop the hyphens between syllables when they stand alone in a
    gap ("Her  -  ren"). A hyphen is a short, thin, horizontal mark halfway up the lower-case
    letters; a melisma extender line sits on the baseline instead and is not counted.
    """
    import numpy as np  # noqa: PLC0415

    import cv2  # noqa: PLC0415

    img_h, img_w = gray.shape[:2]
    top = int(max(0, min(a.top, b.top)))
    bottom = int(min(img_h, max(a.bottom, b.bottom)))
    x0 = int(max(0, a.right + 1))
    x1 = int(min(img_w, b.left - 1))
    band_h = bottom - top
    if band_h < 6 or x1 - x0 < max(3, 0.12 * band_h):
        return False
    left = int(max(0, a.left))
    right = int(min(img_w, b.right))
    band = np.ascontiguousarray(gray[top:bottom, left:right], dtype=np.uint8)
    if band.size == 0:
        return False
    thr, _ = cv2.threshold(band, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    if float(band.max()) - float(band.min()) < 40:
        return False  # no real contrast: blank paper
    ink = (band <= thr).astype(np.uint8)  # Otsu: above the threshold is paper (it can be 0 on a pure black-and-white image)
    # Where the bodies of the lower-case letters are: the rows the two words have the most ink in
    words_ink = np.concatenate([ink[:, : max(1, x0 - left)], ink[:, min(ink.shape[1] - 1, x1 - left) :]], axis=1)
    rows = words_ink.sum(axis=1).astype(float)
    if rows.max() <= 0:
        return False
    body = np.nonzero(rows >= 0.4 * rows.max())[0]
    body_top, body_bottom = float(body[0]), float(body[-1])
    body_h = max(body_bottom - body_top, 0.25 * band_h)
    gap = np.ascontiguousarray(ink[:, x0 - left : x1 - left])
    count, _, stats, centroids = cv2.connectedComponentsWithStats(gap, connectivity=8)
    for k in range(1, int(count)):
        cx0, cy0, cw, ch = (int(v) for v in stats[k][:4])
        cy = float(centroids[k][1])
        if cx0 == 0 or cx0 + cw >= gap.shape[1]:
            continue  # cut off by the box edge: part of a letter
        if ch > max(2.0, 0.18 * band_h) or cw < 1.5 * ch or cw < 0.1 * band_h or cw > 1.5 * band_h:
            continue
        if body_top + 0.15 * body_h <= cy <= body_bottom - 0.15 * body_h:
            return True
    return False


def _restore_hyphens(line: list[Word], gray: Any) -> list[Word]:
    """Puts back hyphens the OCR missed, as "-" words, so the syllables get begin/middle/end."""
    if gray is None or not line:
        return line
    out = [line[0]]
    for a, b in zip(line, line[1:]):
        a_text, b_text = a.text.strip(), b.text.strip()
        joined = a_text.endswith(("-", "–", "—")) or b_text.startswith(("-", "–", "—"))
        if not joined and VERSE_PREFIX.sub("", a_text) and _hyphen_between(gray, a.orig or a, b.orig or b):
            out.append(Word("-", a.right, a.top, b.left, a.bottom))
        out.append(b)
    # A word cut by the end of the crop or the system ("ver -" ... "bor - gen")
    last = line[-1]
    text = last.text.strip()
    if not text.endswith(("-", "–", "—")) and VERSE_PREFIX.sub("", text):
        seen = last.orig or last
        h = seen.bottom - seen.top
        edge = Word("", seen.right + 2.5 * h, seen.top, seen.right + 2.5 * h, seen.bottom)
        if _hyphen_between(gray, seen, edge):
            out.append(Word("-", last.right, last.top, edge.left, last.bottom))
    return out


def _syllables(line: list[Word]) -> list[Syllable]:
    pieces: list[tuple[str, float, bool]] = []  # text, x, continues into the next syllable
    starts_joined = False  # the line begins with a hyphen: the word began on the line before
    for w in line:
        # Verse numbers printed before the first word, e.g. "1.The" or "2. They"
        text = VERSE_PREFIX.sub("", w.text.strip())
        if not text or set(text) <= set("_"):
            continue
        if set(text) <= set("-–—"):
            if pieces:
                t, x, _ = pieces[-1]
                pieces[-1] = (t, x, True)
            else:
                starts_joined = True
            continue
        parts = re.split(r"[-–—]", text)
        n_chars = max(sum(len(p) for p in parts), 1)
        width = w.right - w.left
        pos = w.left
        for i, p in enumerate(parts):
            share = width * (len(p) / n_chars)
            if p:
                pieces.append((p, pos + share / 2, i < len(parts) - 1))
            elif i == 0 and len(parts) > 1:
                # leading hyphen, "-bor": joins the syllable before
                if pieces:
                    t, x, _ = pieces[-1]
                    pieces[-1] = (t, x, True)
                else:
                    starts_joined = True
            pos += share
    result = []
    prev_continues = starts_joined
    for text, x, continues in pieces:
        if prev_continues and continues:
            syl = "middle"
        elif prev_continues:
            syl = "end"
        elif continues:
            syl = "begin"
        else:
            syl = "single"
        result.append(Syllable(text, x, syl))
        prev_continues = continues
    return result


def _monotonic(values: list[float]) -> list[float]:
    """Closest non-decreasing sequence (pool adjacent violators)."""
    blocks: list[list[float]] = []  # [sum, count]
    for v in values:
        blocks.append([v, 1])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
            s2, c2 = blocks.pop()
            blocks[-1][0] += s2
            blocks[-1][1] += c2
    out: list[float] = []
    for total, count in blocks:
        out.extend([total / count] * int(count))
    return out


def _align(syllables: list[Syllable], slots: list[tuple[float, Any]]) -> list[tuple[Syllable, Any]]:
    """Monotonic match of syllables to beats by x. Beats may stay empty (melisma), syllables may be dropped."""
    n, m = len(syllables), len(slots)
    if n == 0 or m == 0:
        return []
    xs = [s[0] for s in slots]
    spacing = sorted(b - a for a, b in zip(xs, xs[1:])) or [50.0]
    skip_cost = max(spacing[len(spacing) // 2], 10.0) * 1.2
    inf = float("inf")
    # dp[i][j]: best cost using first i syllables and first j slots
    dp = [[inf] * (m + 1) for _ in range(n + 1)]
    back: list[list[Any]] = [[None] * (m + 1) for _ in range(n + 1)]
    for j in range(m + 1):
        dp[0][j] = 0.0
    for i in range(1, n + 1):
        dp[i][0] = dp[i - 1][0] + skip_cost
        back[i][0] = "skip_syl"
        for j in range(1, m + 1):
            best, how = dp[i][j - 1], "skip_slot"
            c = dp[i - 1][j] + skip_cost
            if c < best:
                best, how = c, "skip_syl"
            c = dp[i - 1][j - 1] + abs(syllables[i - 1].x - xs[j - 1])
            if c < best:
                best, how = c, "match"
            dp[i][j], back[i][j] = best, how
    pairs = []
    i, j = n, m
    while i > 0:
        how = back[i][j]
        if how == "match":
            pairs.append((syllables[i - 1], slots[j - 1][1]))
            i, j = i - 1, j - 1
        elif how == "skip_slot":
            j -= 1
        else:
            i -= 1
    return list(reversed(pairs))


def _add_lyric(note: ET.Element, verse: int, syl: Syllable) -> None:
    for existing in note.findall("lyric"):
        if existing.get("number") == str(verse):
            return
    lyric = ET.Element("lyric", number=str(verse))
    ET.SubElement(lyric, "syllabic").text = syl.syllabic
    ET.SubElement(lyric, "text").text = syl.text
    # MusicXML order: lyric goes after notations
    children = list(note)
    idx = len(children)
    for k, c in enumerate(children):
        if c.tag in ("play", "listen"):
            idx = k
            break
    note.insert(idx, lyric)


def attach_lyrics(
    score: ET.Element,
    rec: Recognition,
    voices: list[VoicePart],
    words_in: list[dict[str, Any]],
    gray: Any = None,
) -> int:
    """Adds <lyric> elements to the one-voice parts of `score`. Returns how many syllables were placed.

    `gray` is the same image the words were read from (grayscale numpy array); with it,
    hyphens the OCR missed between syllables are found on the image.
    """
    if gray is not None and rec.image_size != (0, 0) and (gray.shape[1], gray.shape[0]) != tuple(rec.image_size):
        gray = None  # not the picture the boxes refer to
    words = [
        Word(str(w["text"]), float(w["left"]), float(w["top"]), float(w["right"]), float(w["bottom"]))
        for w in words_in
        if str(w.get("text", "")).strip()
    ]
    # Dynamics, part names and other unsung words are dropped line by line in _in_lyric_band,
    # after whole lines have been checked for page text. Printed verse numbers ("1." alone, or
    # stuck to the first word as "1.The") are kept: they say which verse a line is.
    parts = score.findall("part")
    placed = 0
    words, staffs = _level(words, rec.staffs)

    by_box: dict[int, list[Word]] = {}
    for w in words:
        box = _box_for(w, staffs)
        if box is not None:
            by_box.setdefault(id(box), []).append(w)

    for box in staffs:
        box_words = by_box.get(id(box), [])
        if not box_words or box.slot < 0:
            continue
        below = [b.top for b in rec.staffs if b.system == box.system and b.top > box.bottom]
        box_words = _in_lyric_band(box, box_words, min(below) if below else None)
        if not box_words:
            continue
        anchors = [a for a in rec.anchors if a.system == box.system and a.part == box.slot]
        beats: dict[tuple[int, Fraction], list[NoteAnchor]] = {}
        for a in anchors:
            g = rec.global_measure(box.slot, box.system, a.measure)
            if g is not None:
                beats.setdefault((g, a.onset), []).append(a)
        # Beats in time order. Their x positions come from the model's attention and can be
        # slightly out of order; make them non-decreasing so neighbouring beats can't swap.
        keys = sorted(beats.keys())
        xs = _monotonic([sum(a.x for a in beats[k]) / len(beats[k]) for k in keys])
        slots = list(zip(xs, keys))
        target_parts = [
            parts[k]
            for k, v in enumerate(voices)
            if k < len(parts) and v.slots[box.system] == box.slot and not is_keyboard(v.code)
        ]
        cue_groups = _cue_groups(rec, box, target_parts, xs)
        # Each singer's syllables go only to beats where that singer starts a note: two voices
        # on one staff have their own rhythm, and a syllable matched to a beat where only the
        # other voice moves would be lost.
        groups: dict[tuple, tuple[list, list[ET.Element]]] = {}
        for part in target_parts:
            notes = [(slot, note_at(part, *slot[1])) for slot in slots]
            mine = [(slot, n) for slot, n in notes if n is not None]
            key = tuple(slot[1] for slot, _ in mine)
            groups.setdefault(key, ([slot for slot, _ in mine], []))[1].append(part)
        for verses, line in _numbered_lines(box_words):
            syllables = _syllables(_restore_hyphens(line, gray))
            hits: set[int] = set()
            # Syllables of a verse sung to small notes (choirscan.cue) go on those notes
            for g, (lo, hi, start, end, cue_slots) in cue_groups.items():
                inside = [s for s in syllables if lo <= s.x <= hi]
                normal = sum(1 for (m, o) in keys if m == g and start <= o < end)
                if len(inside) <= normal:
                    continue
                syllables = [s for s in syllables if not lo <= s.x <= hi]
                for syl, onset in _align(inside, cue_slots):
                    for part in target_parts:
                        note = cue_note_at(part, g, onset)
                        if note is not None:
                            for verse in verses:
                                _add_lyric(note, verse, syl)
                            hits.add(id(syl))
            for part_slots, group in groups.values():
                for syl, (measure, onset) in _align(syllables, part_slots):
                    for part in group:
                        note = note_at(part, measure, onset)
                        if note is not None:
                            for verse in verses:
                                _add_lyric(note, verse, syl)
                            hits.add(id(syl))
            placed += len(hits)
    _join_across_lines(parts)
    return placed


def _level(words: list[Word], staffs: list[StaffBox]) -> tuple[list[Word], list[StaffBox]]:
    """Turns a tilted photo level: words and staff boxes as if the page were straight.

    On a photo taken at a slight angle a lyric line climbs or falls across the page, so its
    right end can sit level with the staff above it, or with the next verse's line. The tilt
    comes from homr's staff lines (StaffBox.tilt, the median over all staves); words are moved
    up or down by tilt * x, and each box shrinks to the staff's own height around its middle.
    Only heights change, so x positions (and the words' boxes on the image, kept in .orig)
    stay as they were.
    """
    tilts = sorted(b.tilt for b in staffs if b.slot >= 0) or [0.0]
    tilt = tilts[len(tilts) // 2]
    if abs(tilt) < 0.005:  # under half a pixel in a hundred: nothing to straighten
        return words, staffs

    def lift(x: float) -> float:
        return tilt * x

    level_words = [
        Word(w.text, w.left, w.top - lift(w.cx), w.right, w.bottom - lift(w.cx), orig=w) for w in words
    ]
    level_boxes = []
    for b in staffs:
        middle = (b.top + b.bottom) / 2 - lift((b.left + b.right) / 2)
        half = max((b.bottom - b.top) - abs(b.tilt) * (b.right - b.left), 0.5 * (b.bottom - b.top)) / 2
        level_boxes.append(replace(b, top=middle - half, bottom=middle + half))
    return level_words, level_boxes


def _cue_groups(
    rec: Recognition, box: StaffBox, parts: list[ET.Element], xs: list[float]
) -> dict[int, tuple[float, float, Fraction, Fraction, list[tuple[float, Fraction]]]]:
    """The small notes of each bar of this staff: bar -> (left x, right x, start, end in
    whole notes, [(x, onset)] of each small note)."""
    by_bar: dict[int, list[NoteAnchor]] = {}
    for a in rec.cue_anchors:
        if a.system == box.system and a.part == box.slot:
            g = rec.global_measure(box.slot, box.system, a.measure)
            if g is not None:
                by_bar.setdefault(g, []).append(a)
    if not by_bar:
        return {}
    gaps = sorted(b - a for a, b in zip(xs, xs[1:]) if b > a)
    pad = (gaps[len(gaps) // 2] if gaps else 40.0) * 0.5
    out = {}
    for g, anchors in by_bar.items():
        anchors.sort(key=lambda a: a.onset)
        x = [a.x for a in anchors]
        end = anchors[-1].onset
        for part in parts:
            for n in cue_notes(part, g):
                end = max(end, Fraction(n.get(CUE_ONSET)) + Fraction(n.get(CUE_LENGTH)))
        slots = [(xx, a.onset) for xx, a in zip(_monotonic(x), anchors)]
        out[g] = (min(x) - pad, max(x) + pad, anchors[0].onset, end, slots)
    return out


def cue_notes(part: ET.Element, measure: int) -> list[ET.Element]:
    measures = part.findall("measure")
    if measure >= len(measures):
        return []
    return [n for n in measures[measure].findall("note") if n.get(CUE_ONSET) is not None]


def cue_note_at(part: ET.Element, measure: int, onset: Fraction) -> ET.Element | None:
    """The small note (choirscan.cue) of a part that starts at `onset` in bar `measure`."""
    for n in cue_notes(part, measure):
        if Fraction(n.get(CUE_ONSET)) == onset:
            return n
    return None


def _join_across_lines(parts: list[ET.Element]) -> None:
    """Fixes words split over two systems: after a "begin"/"middle" syllable in a verse, the
    next syllable of that verse continues the word even though it starts a new lyric line."""
    for part in parts:
        open_words: dict[str, bool] = {}
        for note in part.iter("note"):
            for lyric in note.findall("lyric"):
                number = lyric.get("number", "1")
                syllabic = lyric.find("syllabic")
                if syllabic is None:
                    continue
                if open_words.get(number):
                    if syllabic.text == "single":
                        syllabic.text = "end"
                    elif syllabic.text == "begin":
                        syllabic.text = "middle"
                open_words[number] = syllabic.text in ("begin", "middle")
