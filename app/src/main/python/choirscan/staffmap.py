"""First guess at who sings on each staff, system by system, before the user corrects it.

The guess only needs to be right for the common cases; the staff map screen lets the
user rename any staff, and its edits carry over to systems with the same staves.
"""

from __future__ import annotations

from collections import Counter

Labels = list[list[str]]

DEFAULTS: dict[int, Labels] = {
    1: [["S"]],
    2: [["S", "A"], ["T", "B"]],
    3: [["S"], ["A"], ["T", "B"]],
    4: [["S"], ["A"], ["T"], ["B"]],
}


def _for_count(n: int, preferred: Labels | None) -> Labels:
    if preferred and len(preferred) == n:
        return [list(x) for x in preferred]
    if n in DEFAULTS:
        return [list(x) for x in DEFAULTS[n]]
    if n == 5:
        return [["Solo"], ["S"], ["A"], ["T"], ["B"]]
    return [list(x) for x in DEFAULTS[4]] + [[] for _ in range(n - 4)]


KEYBOARD_CODES = {"PnoR", "PnoL", "OrgR", "OrgL", "Ped"}


def _keyboard_kind(preferred: Labels | None) -> str | None:
    """"Pno" or "Org" when the user's last layout read a keyboard part, else None (skip it)."""
    codes = {c for line in preferred or [] for c in line}
    if codes & {"OrgR", "OrgL", "Ped"}:
        return "Org"
    if codes & {"PnoR", "PnoL"}:
        return "Pno"
    return None


def guess(
    systems: list[list[int]], preferred: Labels | None = None, sung: list[list[bool]] | None = None,
    open_pairs: list[list[bool]] | None = None,
) -> list[Labels]:
    """systems: for each system, the 5-line staves of each staff object top to bottom
    (1, or 2 for a piano/organ grand staff). Returns the singers on every 5-line staff.

    Grand staves are left empty (accompaniment), unless the user's last layout read a
    piano or organ: then they get the two hands (and an organ's pedal staff, the single
    staff right under its grand staff at the bottom, the pedals). The most common number
    of sung staves sets the main layout; the user's last layout wins if some system has
    its staff count, and a tie goes to the larger count. A system with one more
    staff gets a Solo staff on top; one with fewer gets the merged layout for its count
    (e.g. 3 staves: S / A / T B). A braced pair of staves is sung (not a keyboard) when
    sung staves come below it, or when [sung] (lyrics under it, per staff object) says so.
    A sung pair with treble clefs on both staves ([open_pairs]) is two voices of their own
    (S / A of an SATB piece), not a hymn's SA / TB.
    """
    kind = _keyboard_kind(preferred)
    pedals = kind == "Org" and any("Ped" in line for line in preferred or [])
    sung_pref = [line for line in preferred or [] if not set(line) & KEYBOARD_CODES] or None
    if preferred and sung_pref and any(not line for line in sung_pref) and kind:
        # Empty lines of an old "+ piano" layout: drop them, the keyboard is labelled now
        sung_pref = [line for line in sung_pref if line] or None

    def is_pedal(row: list[int], i: int) -> bool:
        return pedals and i == len(row) - 1 and i > 0 and row[i] == 1 and row[i - 1] == 2

    row_index = {id(row): k for k, row in enumerate(systems)}
    sung_flags = sung

    def voices_pair(row: list[int], i: int) -> bool:
        """A braced pair of staves with sung staves below it (Alto 1 and 2) or lyrics under
        it (a hymn's SA / TB), not a keyboard."""
        if row[i] != 2:
            return False
        k = row_index.get(id(row))
        if sung_flags and k is not None and k < len(sung_flags) and i < len(sung_flags[k]):
            # Lyrics between the two staves decide (a bass guitar or cello under a
            # piano isn't a reason to sing the piano part)
            return sung_flags[k][i]
        return any(n == 1 and not is_pedal(row, j) for j, n in enumerate(row) if j > i)

    sung_counts = [
        sum(n for i, n in enumerate(row) if (n == 1 and not is_pedal(row, i)) or voices_pair(row, i))
        for row in systems
    ]
    counts = Counter(c for c in sung_counts if c > 0)
    # The last layout's count wins if some system has it; a count only braced pairs give
    # (an opening for upper voices, a hymn's SA / TB) doesn't when systems of single staves differ
    has_singles = [any(st == 1 and not is_pedal(row, i) for i, st in enumerate(row)) for row in systems]
    single_counts = {c for c, single in zip(sung_counts, has_singles) if c > 0 and single}
    if sung_pref and len(sung_pref) in counts and (not single_counts or len(sung_pref) in single_counts):
        main_n = len(sung_pref)
    else:
        pick = Counter({c: n for c, n in counts.items() if c in single_counts}) or counts
        main_n = max(pick, key=lambda c: (pick[c], c)) if pick else 0
    base = _for_count(main_n, sung_pref) if main_n else []
    out: list[Labels] = []
    for row, n in zip(systems, sung_counts):
        singles = any(st == 1 and not is_pedal(row, i) for i, st in enumerate(row))
        k = row_index.get(id(row))
        open_row = bool(
            open_pairs and k is not None and k < len(open_pairs)
            and all(open_pairs[k][i] for i in range(min(len(row), len(open_pairs[k]))) if voices_pair(row, i))
        )
        if n and not singles and open_row and main_n > n and all(len(x) == 1 for x in base[:n]):
            # Braced staves each with its own words: the top voices of the main layout
            sung = [list(x) for x in base[:n]]
        elif n and not singles:
            # Only braced pairs sing here (a hymn's SA / TB): the layout for that many staves
            sung = _for_count(n, None)
        elif n == main_n:
            sung = [list(x) for x in base]
        elif n == main_n + 1 and main_n > 0:
            sung = [["Solo"]] + [list(x) for x in base]
        elif n > main_n + 1 and main_n > 0:
            sung = [list(x) for x in base] + [[] for _ in range(n - main_n)]
        else:
            sung = _for_count(n, None) if n else []
        labels: Labels = []
        it = iter(sung)
        for i, staves in enumerate(row):
            if voices_pair(row, i):
                labels += [next(it, []), next(it, [])]
            elif staves == 2:
                labels += [[kind + "R"], [kind + "L"]] if kind else [[], []]
            elif is_pedal(row, i):
                labels.append(["Ped"])
            else:
                labels.append(next(it, []))
        out.append(labels)
    return out


# ---- Names printed at the start of each staff ("Soprano", "T. B.", "Tenor I II", "Solo")

_BASE = {
    # Older and Italian/Latin editions: Canto, Cantus, Altus, Tenore, Bassus
    "canto": "S", "cantus": "S", "superius": "S", "discantus": "S",
    "altus": "A", "contratenor": "A", "tenore": "T", "bassus": "B",
    "s": "S", "sop": "S", "sopr": "S", "soprano": "S", "sopranos": "S", "soprani": "S",
    "a": "A", "alt": "A", "alto": "A", "altos": "A", "alti": "A", "contralto": "A",
    "t": "T", "ten": "T", "tenor": "T", "tenors": "T", "tenori": "T",
    "b": "B", "bs": "B", "bass": "B", "basses": "B", "bassi": "B", "basso": "B",
    "bar": "Br", "bari": "Br", "baritone": "Br", "baritones": "Br",
}
_PAIRS = {"men": ["T", "B"], "mens": ["T", "B"], "women": ["S", "A"], "womens": ["S", "A"],
          "satb": ["S", "A", "T", "B"], "ssa": ["S", "A"], "ttb": ["T", "B"], "sa": ["S", "A"], "tb": ["T", "B"]}
# The whole choir on one staff ("Choir", "Tutti", "All")
_ALL = {"choir", "chorus", "tutti"}
ALL = "*"
_SOLO = {"solo", "soloist", "soli"}
# The tune everyone sings ("Melody", "Unison"): the whole choir, men an octave down, whatever
# the clef; a "Descant" over it is a line of its own (hymnals: Glory & Praise, Pietà)
_UNISON = {"melody", "unison", "tune"}
UNISON = "="
_DESCANT = {"descant", "desc"}
_SKIP = {"piano", "pno", "pf", "organ", "org", "keyboard", "kbd", "accomp", "accompaniment", "manuals", "pedal", "ped",
         "continuo", "bc", "cembalo", "harpsichord"}
# A voice named by its number in older editions (Quinto, Sextus): which voice it doubles
# comes from the staff above it
_EXTRA = {"quinto", "quintus", "sesto", "sextus", "vagans"}
EXTRA = "?"
_NUM = {"1": "1", "2": "2", "3": "3", "i": "1", "ii": "2", "iii": "3"}


def parse_name(text: str) -> list[str] | None:
    """Voice codes for a printed staff name, [] for a staff to skip (piano), None if not a name."""
    t = text.lower().replace("’", "'").replace("'s", "s")
    for ch in ".,:;/&+-()*†‡#":
        t = t.replace(ch, " ")
    # OCR glues or splits words: "BARITONESOLO", "TEN OR"
    for solo in _SOLO:
        if solo in t.replace(" ", ""):
            return ["Solo"]
    # Bar numbers ("7 S." at the start of a system) aren't part of a name
    raw = [tok for tok in t.split() if not (tok.isdigit() and tok not in _NUM)]
    joined: list[str] = []
    for tok in raw:
        if joined and joined[-1] + tok in _BASE and joined[-1] not in _BASE and tok not in _NUM:
            joined[-1] += tok
        else:
            joined.append(tok)
    t = " ".join(joined)
    # Glued forms: S1, T2, SA, TB, S12
    tokens: list[str] = []
    for tok in t.split():
        if len(tok) <= 3 and tok[0] in "satb" and all(c in "satb123" for c in tok) and tok not in _BASE and tok not in _PAIRS:
            tokens.extend(tok)
        else:
            tokens.append(tok)
    if not tokens:
        return None
    if any(tok in _SKIP for tok in tokens):
        return []
    if any(tok in _SOLO for tok in tokens) or tokens[0] in _DESCANT:
        return ["Solo"]
    # "Melody", "Melody (a tempo)"; not "Alto (Melody)", which names the alto
    if tokens[0] in _UNISON and not any((tok in _BASE and len(tok) > 1) or tok in _PAIRS for tok in tokens):
        return [UNISON]
    if len(tokens) == 1 and tokens[0] in _EXTRA:
        return [EXTRA]
    if tokens[0] in _ALL and not any(tok in _BASE or tok in _NUM for tok in tokens[1:]):
        return [ALL]
    known = [tok for tok in tokens if tok in _BASE or tok in _PAIRS or tok in _NUM]
    # Single letters and numerals only count when nothing else is around (not a stray "a" of a lyric)
    if not known or len(known) < len(tokens) and all(len(k) <= 1 or k in _NUM for k in known):
        return None
    # "1 A." (the number printed before the voice): number after it
    lead = []
    while known and known[0] in _NUM:
        lead.append(known.pop(0))
    if lead:
        i = next((k for k, tok in enumerate(known) if tok in _BASE), None)
        if i is None:
            return None
        known[i + 1:i + 1] = lead
    codes: list[str] = []
    last: str | None = None
    numbered = False
    for tok in known:
        if tok in _PAIRS:
            codes.extend(_PAIRS[tok])
            last, numbered = None, False
        elif tok in _BASE:
            last, numbered = _BASE[tok], False
            codes.append(last)
        elif last is not None:
            num = last + _NUM[tok]
            if not numbered:
                codes[-1] = num
                numbered = True
            else:
                codes.append(num)
    out: list[str] = []
    for c in codes:
        if c not in out:
            out.append(c)
    return out[:4] or None


def names_from_words(
    systems: list[list[tuple[float, float, float, float, int]]], words: list[dict]
) -> list[list[list[str] | None]]:
    """The printed name of every 5-line staff, from OCR words at the start of each system.

    systems: per system, each staff object as (top, bottom, left, right, lines).
    Names are left of where the staves start; each word goes to the staff whose band
    (halfway to the next staff) it is in. A staff showing only a number ("1", "2") takes
    the voice of its numbered neighbour ("A. 2" below it makes it A1). A name printed
    just above the first staff where the system starts ("BARITONE SOLO") counts for it
    when nothing is left of it.
    Returns per system, per 5-line staff: codes, [] (skip), or None (no name found).
    """
    out: list[list[list[str] | None]] = []
    prev_bottom: float | None = None
    for row in systems:
        row_top = min((r[0] for r in row), default=0.0)
        # Text above a system's first staff that sits nearer the system before belongs to it
        floor = (prev_bottom + row_top) / 2 if prev_bottom is not None and prev_bottom < row_top else None
        prev_bottom = max((r[1] for r in row), default=prev_bottom)
        lines: list[tuple[float, float, float, float]] = []  # (top, bottom, left, right) per 5-line staff
        for top, bottom, left, right, n in row:
            h = (bottom - top) / n
            lines.extend((top + i * h, top + (i + 1) * h, left, right) for i in range(n))
        if not lines:
            out.append([])
            continue
        h = sorted(b - t for t, b, _, _ in lines)[len(lines) // 2]
        h = min(h, sorted(b - t for t, b, _, _ in lines)[0] * 1.5)
        bands = []
        for i, (top, bottom, _l, _r) in enumerate(lines):
            lo = (lines[i - 1][1] + top) / 2 if i > 0 else top - 1.0 * h
            hi = (bottom + lines[i + 1][0]) / 2 if i + 1 < len(lines) else bottom + 1.0 * h
            bands.append((lo, hi))
        found: list[list[dict]] = [[] for _ in lines]
        above: list[list[dict]] = [[] for _ in lines]
        for w in words:
            wl, wr = float(w["left"]), float(w["right"])
            cy = (float(w["top"]) + float(w["bottom"])) / 2
            if floor is not None and cy < floor:
                continue  # nearer the system above: its names, not this one's
            for i, (top, bottom, left, _right) in enumerate(lines):
                if wr <= left + 0.3 * h and wl >= left - 14 * h and bands[i][0] <= cy < bands[i][1]:
                    found[i].append(w)
                    break
            else:
                # Just above a staff where it starts ("soprano", "BARITONE SOLO"); the first
                # staff of a system has more room above it
                for i, (top, _bottom, left, right) in enumerate(lines):
                    reach = 2.5 * h if i == 0 else 1.0 * h
                    # A lower staff of a grand staff object only has its share of the box: its
                    # lines start a little below that share's top ("Melody" over the second
                    # staff of a hymnal's Descant / Melody pair)
                    into = 0.35 * h if i > 0 and lines[i - 1][1] == top else 0.0
                    # A whole word ("Soprano", "SOLO"), not a stray letter read off a note
                    if len("".join(ch for ch in str(w["text"]) if ch.isalpha())) < 3:
                        continue
                    if top - reach <= cy < top + into and left - 2 * h <= wl <= left + 0.25 * (right - left):
                        above[i].append(w)
                        break

        def text(ws: list[dict]) -> str:
            # Reading order: rows of text (a word's own height apart), then left to right
            tall = sorted(float(w["bottom"]) - float(w["top"]) for w in ws)[len(ws) // 2]
            ws = sorted(ws, key=lambda w: (round(float(w["top"]) / max(tall * 0.8, 1)), float(w["left"])))
            return " ".join(str(w["text"]) for w in ws)

        names: list[list[str] | None] = [parse_name(text(ws)) if ws else None for ws in found]
        nums = [_number_only(text(ws)) if ws else None for ws in found]
        for i, num in enumerate(nums):
            if names[i] is None and num:
                for j in (i - 1, i + 1):
                    if 0 <= j < len(names) and names[j] and len(names[j]) == 1:
                        base = names[j][0].rstrip("123")
                        if base in ("S", "A", "T", "B", "Br"):
                            names[i] = [base + num]
                            if names[j] == [base]:
                                names[j] = [base + ("2" if num == "1" else "1")]
                            break
        for i, ws in enumerate(above):
            if names[i] is None and ws:
                kept = [w for w in ws if not _number_only(str(w["text"]))]
                if not kept:
                    continue
                # Each row of text on its own, nearest the staff first: a name opens its row,
                # unlike a tempo or expression line ("With extreme ten-derness")
                tall = sorted(float(w["bottom"]) - float(w["top"]) for w in kept)[len(kept) // 2]
                rows_of: dict[int, list[dict]] = {}
                for w in kept:
                    rows_of.setdefault(round(float(w["top"]) / max(tall * 0.8, 1)), []).append(w)
                line = next(
                    (text(r) for _, r in sorted(rows_of.items(), reverse=True) if _starts_with_name(text(r))), None
                )
                if line is None:
                    continue
                got = parse_name(line)
                if got:
                    names[i] = got
        out.append(names)
    return out


def _starts_with_name(text: str) -> bool:
    """Whether a line of text above a staff opens with a part's name ("Soprano", "BARITONE
    SOLO", "Tutti"), not with other words that happen to hold one ("With extreme ten-derness")."""
    t = text.lower()
    for ch in ".,:;/&+-()*[]":
        t = t.replace(ch, " ")
    words = [w for w in t.split() if not w.isdigit()]
    if not words:
        return False
    first = words[0]
    return (
        first in _BASE or first in _PAIRS or first in _ALL or first in _EXTRA or first in _SKIP
        or first in _UNISON or first in _DESCANT
        or any(first.startswith(x) for x in _SOLO) or any(first.startswith(x) and len(x) > 2 for x in _BASE)
    )


def _number_only(text: str) -> str | None:
    """"1", "*2", "II" alone: the number of a divided part, else None."""
    t = "".join(ch for ch in text.lower() if ch.isalnum() or ch == " ").split()
    # A lone "I" is more often a misread "T" or a stray mark than a part number
    if len(t) == 1 and t[0] in _NUM and t[0] != "i":
        return _NUM[t[0]]
    return None


def label_systems(
    rows: list[list[int]],
    names: list[list[list[str] | None]],
    preferred: Labels | None = None,
    sung: list[list[bool]] | None = None,
    open_pairs: list[list[bool]] | None = None,
    clefs: list[list[str]] | None = None,
) -> list[Labels]:
    """Who sings on every staff of every system: printed names first.

    A system with printed names takes them (staves without one get the guess). A system
    without any keeps the parts of the system before it when it has as many 5-line
    staves (a brace found on one page and a bracket missed on the next don't matter),
    since scores name the parts again whenever they change; with fewer staves and a
    solo before, a lone sung staff is the solo. Only the first system, or one whose
    staves changed without names, falls back to the guess from the staff count.
    """
    guessed = guess(rows, preferred, sung, open_pairs)

    def sung_lines(lab: Labels) -> list[int]:
        return [i for i, x in enumerate(lab) if x and not set(x) & KEYBOARD_CODES]

    # The choir's voices, from systems of several sung staves (named, else guessed)
    choir: list[str] = []
    for s, row in enumerate(rows):
        row_names = names[s] if s < len(names) else []
        lab = [list(n) if n is not None else list(g) for g, n in zip(guessed[s], row_names)] or guessed[s]
        if len(sung_lines(lab)) >= 2:
            for x in lab:
                for c in x:
                    if c not in choir and c not in ("Solo", ALL, UNISON, EXTRA) and c not in KEYBOARD_CODES:
                        choir.append(c)
    out: list[Labels] = []
    for s, row in enumerate(rows):
        row_names = names[s] if s < len(names) else []
        base = guessed[s]
        if any(n is not None for n in row_names):
            lab = [
                list(g) if n is None or (n == [] and set(g) & KEYBOARD_CODES) else list(n)
                for g, n in zip(base, row_names)
            ]
            if s > 0 and sum(rows[s - 1]) == sum(row) and len(out[-1]) == len(lab):
                # Short names the reader doesn't know ("C.", "Q.") keep the part of the line
                # before, as does a name the line before had numbered ("T" after "T1")
                prev = out[-1]

                def base(x: list[str]) -> list[str]:
                    return [c.rstrip("123") for c in x]

                # Only when the names say it's the same layout as the line before
                same = all(n is None or base(x) == base(p) for x, p, n in zip(lab, prev, row_names))
                lab = lab if not same else [
                    list(p) if n is None or (len(x) == 1 and len(p) == 1 and p[0].rstrip("123") == x[0] != p[0]) else x
                    for x, p, n in zip(lab, prev, row_names)
                ]
            lab = _number_repeats(lab)
            lab = _voice_order(lab, row_names)
        elif s > 0 and sum(rows[s - 1]) == sum(row) and not _clefs_changed(clefs, s):
            lab = [list(x) for x in out[-1]]
        else:
            lab = [list(x) for x in base]
            prev = out[-1] if out else []
            sung = [i for i, x in enumerate(lab) if x and not set(x) & KEYBOARD_CODES]
            if len(sung) == 1 and any("Solo" in x for x in prev):
                lab[sung[0]] = ["Solo"]
            elif len(sung) == 1 and len(choir) > 1:
                # One unnamed staff in a choral piece: a unison line everyone sings
                lab[sung[0]] = list(choir[:4])
        lab = _whole_choir(row, lab, choir, clefs[s] if clefs and s < len(clefs) else None)
        out.append(_below_keyboard(row, lab))
    return out


def _clefs_changed(clefs: list[list[str]] | None, s: int) -> bool:
    """Whether a staff of system s has another clef than in the system before (a hymn's
    Descant / Melody pair in treble clef, then the verses' SA / TB in treble and bass):
    then it isn't the same parts again, though the staff count is."""
    if not clefs or s < 1 or s >= len(clefs) or len(clefs[s]) != len(clefs[s - 1]):
        return False
    return any(a and b and a != b for a, b in zip(clefs[s - 1], clefs[s]))


_RANK = {"S": 0.0, "A": 1.0, "T": 2.0, "Br": 2.5, "B": 3.0}


def _rank(codes: list[str]) -> list[float]:
    return [_RANK[c.rstrip("123")] for c in codes if c.rstrip("123") in _RANK]


def _voice_order(lab: Labels, row_names: list[list[str] | None]) -> Labels:
    """Voices go top to bottom in score order (S A T B). An unnamed staff whose guess breaks
    that order against the named staves around it (a guessed T above a staff named Alto)
    takes the voice that fits there: the line above a late-entering alto is the soprano."""
    out = [list(x) for x in lab]
    named = [i for i, n in enumerate(row_names) if n and _rank(n)]
    if not named:
        return out
    used = {c.rstrip("123") for i in named for c in row_names[i] or []}
    for i, (x, n) in enumerate(zip(out, row_names)):
        if n is not None or not x or set(x) & KEYBOARD_CODES or not _rank(x):
            continue
        above = [r for j in named if j < i for r in _rank(row_names[j] or [])]
        below = [r for j in named if j > i for r in _rank(row_names[j] or [])]
        lo, hi = max(above, default=-1.0), min(below, default=9.0)
        if all(lo < r < hi for r in _rank(x)):
            continue
        fits = [v for v in ("S", "A", "T", "B") if lo < _RANK[v] < hi and v not in used]
        if fits:
            out[i] = [fits[0]] if len(x) == 1 or len(fits) == 1 else fits[:len(x)]
            used.update(out[i])
    return out


def _whole_choir(row: list[int], lab: Labels, choir: list[str], clefs: list[str] | None = None) -> Labels:
    """A staff named "Choir": everyone sings it; on a braced pair ("Choir SATB" on a
    treble and a bass staff) the women have the upper staff and the men the lower."""
    out = [list(x) for x in lab]
    bases = {v.rstrip("123") for v in choir}
    if bases and bases <= {"S", "A"}:
        voices = ["S", "A"]  # upper voices
    elif bases and bases <= {"T", "B", "Br"}:
        voices = ["T", "B"]  # men's choir
    else:
        voices = ["S", "A", "T", "B"]
    line = 0
    for n in row:
        if n == 2 and [ALL] in out[line:line + 2]:
            high = [v for v in voices if v.rstrip("123") in ("S", "A")] or ["S", "A"]
            low = [v for v in voices if v.rstrip("123") in ("T", "B", "Br")] or ["T", "B"]
            out[line], out[line + 1] = high, low
        line += n
    def on_staff(i: int) -> list[str]:
        # "Choir" on one staff: the voices written in its clef (a melody in treble clef is the
        # women's, in bass clef the men's); unknown clef: everyone
        clef = clefs[i] if clefs and i < len(clefs) else ""
        if clef == "treble":
            return [v for v in voices if v.rstrip("123") in ("S", "A")] or list(voices)
        if clef == "bass":
            return [v for v in voices if v.rstrip("123") in ("T", "B", "Br")] or list(voices)
        return list(voices)

    # "Melody": everyone, men an octave down
    return [on_staff(i) if x == [ALL] else list(voices) if x == [UNISON] else x for i, x in enumerate(out)]


def _below_keyboard(row: list[int], lab: Labels) -> Labels:
    """Staves under a piano's or organ's grand staff are instruments (a bass guitar, a
    cello), not voices: choirs are printed above the accompaniment. Organ pedals stay."""
    out = [list(x) for x in lab]
    line = 0
    under = False
    for n in row:
        if under and n == 1 and out[line] != ["Ped"]:
            out[line] = []
        if n == 2 and all(not x or set(x) & KEYBOARD_CODES for x in out[line:line + 2]):
            under = True
        line += n
    return out


def _number_repeats(lab: Labels) -> Labels:
    """A system whose staves are named alike ("Tenor", "Tenor"), or with a numbered extra
    voice (Quinto under Tenor), gets numbered parts: T1, T2."""
    lab = [list(x) for x in lab]
    for i, x in enumerate(lab):
        if x == [EXTRA]:
            above = next((lab[j] for j in range(i - 1, -1, -1) if len(lab[j]) == 1 and lab[j][0] != EXTRA), None)
            lab[i] = [above[0].rstrip("123")] if above and above[0].rstrip("123") in ("S", "A", "T", "B", "Br") else []
    for code in ("S", "A", "T", "B", "Br"):
        same = [i for i, x in enumerate(lab) if x == [code]]
        if len(same) >= 2 and not any(x and x[0].startswith(code) and x[0][len(code):].isdigit() for x in lab):
            for k, i in enumerate(same[:3]):
                lab[i] = [f"{code}{k + 1}"]
    return lab


def apply_names(labels: list[Labels], names: list[list[list[str] | None]]) -> list[Labels]:
    """The guess, with every staff that has a printed name taking that name."""
    out = []
    for row, row_names in zip(labels, names):
        # A printed "Piano" or "Organ" means skip, unless the guess already reads that keyboard
        out.append(
            [
                list(lab) if n is None or (n == [] and set(lab) & KEYBOARD_CODES) else list(n)
                for lab, n in zip(row, row_names)
            ]
        )
    return out


_DYNAMICS = {"p", "pp", "ppp", "mp", "mf", "f", "ff", "fff", "sf", "sfz", "fp", "cresc", "dim", "rit", "rall",
             "accel", "simile", "poco", "molto", "sempre", "subito", "espress", "dolce", "legato", "tempo", "a",
             "pizz", "arco", "div", "unis", "ped", "senza", "con", "sord", "ten", "marc", "stacc"}


def _wordlike(text: str) -> bool:
    """A word that could be a sung syllable: letters, not a dynamic or a playing mark."""
    t = "".join(ch for ch in text.lower() if ch.isalpha())
    return len(t) >= 2 and t not in _DYNAMICS


def treble_pairs(clefs: list[list[list[str] | None]]) -> list[list[bool]]:
    """Per system, per staff object: a braced pair with a treble clef on both staves (two
    upper voices, or a piano's two treble hands), not treble and bass (a hymn's SA / TB)."""
    return [[bool(c) and len(c) == 2 and c[0] == c[1] == "treble" for c in row] for row in clefs]


def has_lyrics(systems: list[list[tuple[float, float, float, float, int]]], words: list[dict]) -> list[list[bool]]:
    """Per system, per staff object: whether a row of words (lyrics) runs under its first
    staff. Piano and organ staves have none; a choir's do."""
    out = []
    for row in systems:
        flags = []
        for top, bottom, left, right, n in row:
            if n == 2:  # between the two staves
                lo, hi = top + 0.3 * (bottom - top), top + 0.7 * (bottom - top)
            else:
                h = bottom - top
                lo, hi = bottom, bottom + 1.6 * h
            inside = [
                w for w in words
                if lo <= (float(w["top"]) + float(w["bottom"])) / 2 <= hi
                and left + 0.05 * (right - left) <= float(w["left"]) <= right
                and _wordlike(str(w["text"]))
            ]
            flags.append(len(inside) >= 3)
        out.append(flags)
    return out
