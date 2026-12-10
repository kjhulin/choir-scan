"""The part of crop.png the Check bars screen shows for one bar: the whole printed bar,
from barline to barline, on the singer's own staff, with the lyric lines under it.

positions.json only knows where the notes are, and a box drawn halfway between this
bar's notes and the next bar's cuts the bar short whenever a note is read into the wrong
bar or sits near a barline. So here the staff lines and barlines are found on the image:

- staff lines are rows dark across the bar, grouped in fives with even spacing;
- barlines are columns dark through all five lines of that staff and away from any
  note (a stem only runs through part of the staff, and starts at a notehead);
- the view runs from the barline before the bar's first note to the barline after its
  last one (the staff's ends when there is none), and from a little above the staff
  down to just above the next staff, where the lyrics are.

view(...) returns {"x0", "y0", "x1", "y1"} in crop.png pixels, or None when the staff
can't be found (the app then pads the box itself, as before).
"""

from __future__ import annotations

from typing import Any

LINE_DARK = 0.5  # share of a row's pixels that must be dark for a staff line
BAR_DARK = 0.9  # share of a column, between the outer staff lines, for a barline
MAX_LYRIC_SPACES = 18  # how far under the staff lyrics are looked for, in staff spaces


def _lines(gray: Any, x0: int, x1: int) -> list[float]:
    """y of the dark rows across columns x0..x1, one per line (runs of rows merged)."""
    import numpy as np  # noqa: PLC0415

    band = gray[:, max(x0, 0):max(x1, x0 + 1)]
    dark = (band < 128).mean(axis=1) >= LINE_DARK
    out: list[float] = []
    run: list[int] = []
    for y in np.nonzero(dark)[0]:
        if run and y != run[-1] + 1:
            out.append(sum(run) / len(run))
            run = []
        run.append(int(y))
    if run:
        out.append(sum(run) / len(run))
    return out


def _staves(lines: list[float]) -> list[tuple[float, float]]:
    """(top line, bottom line) of every five evenly spaced lines; other dark rows (a slur,
    a beam, a lyric underscore) in between are passed over."""
    out: list[tuple[float, float]] = []
    used: set[int] = set()
    for i in range(len(lines)):
        if i in used:
            continue
        for j in range(i + 1, min(i + 4, len(lines))):
            sp = lines[j] - lines[i]
            if sp < 4:
                continue
            tol = max(1.5, sp * 0.2)
            picked = [i, j]
            for k in range(2, 5):
                want = lines[i] + sp * k
                best = min(range(j, len(lines)), key=lambda m: abs(lines[m] - want))
                if abs(lines[best] - want) > tol:
                    break
                picked.append(best)
            if len(picked) == 5:
                out.append((lines[i], lines[picked[-1]]))
                used.update(picked)
                break
    return out


def _barlines(gray: Any, top: float, bottom: float, left: float, right: float, sp: float) -> list[float]:
    import numpy as np  # noqa: PLC0415

    h, w = gray.shape[:2]
    y0, y1 = int(top + sp * 0.3), int(bottom - sp * 0.3)
    x0, x1 = max(int(left), 0), min(int(right) + 1, w)
    if y1 - y0 < 4 or x1 - x0 < 4:
        return []
    dark = (gray[y0:y1, x0:x1] < 128).mean(axis=0) >= BAR_DARK
    out: list[float] = []
    run: list[int] = []
    for x in np.nonzero(dark)[0]:
        if run and x != run[-1] + 1:
            if len(run) <= sp:
                out.append(x0 + sum(run) / len(run))
            run = []
        run.append(int(x))
    if run and len(run) <= sp:
        out.append(x0 + sum(run) / len(run))
    return out


def _sticks_out(gray: Any, x: float, top: float, bottom: float, sp: float) -> bool:
    """Whether the dark column at x runs on past the staff: a stem through a chord does,
    a barline of a staff alone in its system doesn't."""
    h, w = gray.shape[:2]
    xi = int(round(x))
    cols = gray[:, max(xi - 1, 0):min(xi + 2, w)]
    above = cols[max(int(top - sp * 1.5), 0):max(int(top - sp * 0.3), 0)]
    under = cols[min(int(bottom + sp * 0.3), h):min(int(bottom + sp * 1.5), h)]
    return any(len(part) and float((part < 128).any(axis=1).mean()) >= 0.8 for part in (above, under))


def view(gray: Any, placed: dict[str, Any], here: list[dict[str, Any]], staff: dict[str, Any]) -> dict[str, float] | None:
    """here: the placed notes of the bar (positions.json), on [staff]."""
    if gray is None or not here:
        return None
    system = here[0]["system"]
    xs = [n["x"] for n in here]
    left, right = float(staff["left"]), float(staff["right"])
    h, w = gray.shape[:2]
    # Staff lines across the bar and its neighbours (wide enough to beat lyric underscores,
    # narrow enough for a photo's slight tilt)
    span = max(max(xs) - min(xs), 120.0)
    lx0 = int(max(left, min(xs) - span))
    lx1 = int(min(right, max(xs) + span))
    staves = _staves(_lines(gray, lx0, lx1))
    if not staves:
        return None
    ys = sorted(n["y"] for n in here)
    mid = ys[len(ys) // 2]
    own = min(staves, key=lambda s: 0 if s[0] <= mid <= s[1] else min(abs(mid - s[0]), abs(mid - s[1])))
    top, bottom = own
    sp = (bottom - top) / 4
    # The other staves of this system: real barlines line up across them, stems don't
    boxes = [s for s in placed.get("staffs", []) if s["system"] == system]
    sys_top = min([s["top"] for s in boxes] + [top]) - sp
    sys_bottom = max([s["bottom"] for s in boxes] + [bottom]) + sp
    others = [s for s in staves if s != own and sys_top <= s[0] and s[1] <= sys_bottom]
    other_bars = [_barlines(gray, a, b, left, right, (b - a) / 4) for a, b in others]
    near = [n["x"] for p in staff.get("voices", []) for n in placed["notes"].get(p, []) if n["system"] == system]
    tol = max(3.0, sp * 0.3)

    def real(b: float) -> bool:
        if b <= left + sp * 2 or any(abs(b - x) <= sp * 0.8 for x in near):
            return False
        if other_bars:
            return any(any(abs(b - o) <= tol for o in bars) for bars in other_bars)
        return not _sticks_out(gray, b, top, bottom, sp)

    bars = [b for b in _barlines(gray, top, bottom, left, right, sp) if real(b)]
    before = [b for b in bars if b < min(xs)]
    after = [b for b in bars if b > max(xs)]
    x0 = max(before) if before else left
    x1 = min(after) if after else right
    # Above: room for high notes and marks. Below: down to the next staff, where the lyrics end.
    below = [s[0] for s in staves if s[0] > bottom + sp]
    end = min(below) - sp * 1.0 if below else bottom + sp * 10
    end = min(max(end, bottom + sp * 4), bottom + sp * MAX_LYRIC_SPACES)
    return {
        "x0": round(max(x0 - sp * 1.5, 0), 1),
        "y0": round(max(top - sp * 4, 0), 1),
        "x1": round(min(x1 + sp * 1.5, w), 1),
        "y1": round(min(end, h), 1),
    }
