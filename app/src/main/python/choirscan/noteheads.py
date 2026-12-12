"""Note positions from the noteheads found on the page, not from the model's attention.

homr places each note it reads where the transformer's attention pointed, which is only
roughly where the note is. homr main's transformer (Dec 2026) points less precisely than
v0.7.1's did: on the Bach chorales a tenth of the notes landed more than a notehead away,
some several notes away, and the lyrics (matched to notes by x) slid onto the wrong notes.

homr's staff detection has also found the noteheads themselves. The chords the model read
(notes that start together) follow each other left to right, and so do the columns of
noteheads, so the two sequences are aligned in order (dynamic programming) and each note
takes the x of its column and the y of its notehead. Where a notehead sits on the staff
must fit the pitch read (with the clef), which keeps the alignment from sliding by a
note where the attention is far off. A chord without a column that fits (a notehead the
detection missed) keeps the attention's position.
"""

from __future__ import annotations

from typing import Any

COLUMN_GAP = 0.6  # noteheads closer than this (staff units, x) are one column
MAX_SHIFT = 30.0  # a chord is moved to a column at most this far (staff units)
SKIP = 20.0  # cost of leaving a chord where the attention put it, in staff units
PITCH = 1.0  # cost per staff step between a notehead and the pitch read, in staff units
MAX_STEPS = 6  # a notehead this far from the pitch counts as this far

Head = tuple[float, float, int]  # x, y (input-image pixels), staff position (1 = bottom line)

_STEPS = "CDEFGAB"
_CLEF_PITCH = {"G": ("G", 4), "F": ("F", 3), "C": ("C", 4)}


def _diatonic(step: str, octave: int) -> int:
    return octave * 7 + _STEPS.index(step)


def _staff_position(pitch: str, clef: str, lower_staff: bool, grand: bool) -> int | None:
    """Where a written pitch (e.g. "F#4" or "F4") sits on the staff: 1 = bottom line, 9 = top
    line; the upper staff of a grand staff starts at 11. None if unknown."""
    try:
        step, octave = pitch[0], int(pitch[-1])
        sign, line = clef[0], int(clef[1])
        clef_step, clef_octave = _CLEF_PITCH[sign]
    except (ValueError, KeyError, IndexError):
        return None
    if step not in _STEPS:
        return None
    position = 2 * line - 1 + _diatonic(step, octave) - _diatonic(clef_step, clef_octave)
    return position + (10 if grand and not lower_staff else 0)


def _chords(symbols: list[Any], grand: bool) -> list[list[tuple[Any, int | None]]]:
    """The notes with a position, grouped by the "chord" tokens that join simultaneous
    symbols, each with where its pitch sits on the staff."""
    groups: list[list[tuple[Any, int | None]]] = []
    current: list[tuple[Any, int | None]] = []
    joined = False
    clefs = {"upper": "G2", "lower": "F4"}
    for s in symbols:
        if s.rhythm == "chord":
            joined = True
            continue
        if not joined and current:
            groups.append(current)
            current = []
        joined = False
        lower = str(getattr(s, "position", "")).startswith("lower")
        if s.rhythm.startswith("clef_"):
            clefs["lower" if lower else "upper"] = s.rhythm.split("_")[1]
        if s.rhythm.startswith("note") and getattr(s, "image_coordinates", None) is not None:
            clef = clefs["lower" if lower else "upper"]
            current.append((s, _staff_position(str(s.pitch), clef, lower, grand)))
        elif not s.rhythm.startswith("rest") and current:
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    return [g for g in groups if g]


def _columns(heads: list[Head], unit: float) -> list[tuple[float, list[Head]]]:
    """(x, its heads) of each column of noteheads, left to right."""
    columns: list[list[Head]] = []
    for h in sorted(heads):
        if columns and h[0] - columns[-1][-1][0] < COLUMN_GAP * unit:
            columns[-1].append(h)
        else:
            columns.append([h])
    return [(sum(h[0] for h in c) / len(c), c) for c in columns]


def _head_for(position: int | None, y: float, heads: list[Head], unit: float) -> tuple[Head, float]:
    """The notehead of a column for a note, and how many staff steps it is off the pitch."""
    if position is None:
        return min(heads, key=lambda h: abs(h[1] - y)), 0.0
    head = min(heads, key=lambda h: (abs(h[2] - position), abs(h[1] - y)))
    return head, float(min(abs(head[2] - position), MAX_STEPS))


def snap(symbols: list[Any], heads: list[Head], unit: float, grand: bool = False) -> int:
    """Moves the notes of `symbols` onto the noteheads `heads` (in input-image pixels, with
    their staff positions; `unit` is the staff's line spacing there, `grand` whether the
    staff is a grand staff). Returns how many chords were moved."""
    if not heads or unit <= 0:
        return 0
    chords = _chords(symbols, grand)
    columns = _columns(heads, unit)
    n, m = len(chords), len(columns)
    if n == 0:
        return 0
    xs = [sorted(s.image_coordinates[0] for s, _ in c)[len(c) // 2] for c in chords]

    def misfit(i: int, j: int) -> float:
        steps = [_head_for(p, s.image_coordinates[1], columns[j][1], unit)[1] for s, p in chords[i]]
        return PITCH * sum(steps) / len(steps)

    inf = float("inf")
    # cost[i][j]: chords[:i] aligned within columns[:j]; move: 0 skip column, 1 skip chord, 2 match
    cost = [[inf] * (m + 1) for _ in range(n + 1)]
    move = [[0] * (m + 1) for _ in range(n + 1)]
    for j in range(m + 1):
        cost[0][j] = 0.0
    for i in range(1, n + 1):
        cost[i][0] = cost[i - 1][0] + SKIP
        move[i][0] = 1
        for j in range(1, m + 1):
            best, how = cost[i][j - 1], 0
            if cost[i - 1][j] + SKIP < best:
                best, how = cost[i - 1][j] + SKIP, 1
            d = abs(xs[i - 1] - columns[j - 1][0]) / unit
            if d <= MAX_SHIFT:
                d += misfit(i - 1, j - 1)
            if d <= MAX_SHIFT and cost[i - 1][j - 1] + d < best:
                best, how = cost[i - 1][j - 1] + d, 2
            cost[i][j], move[i][j] = best, how
    moved = 0
    i, j = n, m
    while i > 0:
        how = move[i][j]
        if how == 0:
            j -= 1
        elif how == 1:
            i -= 1
        else:
            cx, column = columns[j - 1]
            for s, p in chords[i - 1]:
                head, _ = _head_for(p, s.image_coordinates[1], column, unit)
                s.image_coordinates = (cx, head[1])
            moved += 1
            i -= 1
            j -= 1
    return moved
