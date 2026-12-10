"""Joins the highlighted pieces of a section that runs over several pages into one image.

The pieces (one per page or photo, top to bottom in singing order) are stacked into a single
tall image, so the rest of the pipeline reads them as one score: the systems of page 2 simply
follow those of page 1, and positions.json and the player work on the joined image as before.

Photos of different pages are rarely taken at the same distance, and homr resizes the whole
image to one width, so each piece is first scaled to the staff size of the first piece
(measured from the staff-line spacing). Blank paper beside the music is trimmed and the
pieces are left-aligned on white with a gap of a few staff heights between them, so homr never mistakes two pages' systems for one.
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np

# Widest joined image; homr works at 1920 px wide, more only costs memory.
MAX_WIDTH = 2400
# Pieces whose staff size is within this ratio of the first are left as they are.
SCALE_TOLERANCE = 0.08
# Never scale a piece by more than this (a wrong measurement shouldn't wreck it).
MAX_SCALE = 2.5


def _ink(gray: np.ndarray) -> np.ndarray:
    """True where there is ink. A local threshold copes with the shading of photos."""
    return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 31, 15) == 0


def staff_interline(image: np.ndarray) -> float | None:
    """Distance from one staff line to the next, in pixels, or None if no staff is found.

    Down about 400 columns, the centres of thin ink runs (staff lines, mostly) are found;
    the most common distance between neighbouring centres is the line spacing. The mean of
    the distances near that mode gives it to a fraction of a pixel.
    """
    gray = image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    ink = _ink(gray)
    h, w = ink.shape
    cols = ink[:, :: max(1, w // 400)].T.astype(np.int8)
    gaps: list[np.ndarray] = []
    for col in cols:
        padded = np.concatenate(([0], col, [0]))
        d = np.diff(padded)
        starts = np.flatnonzero(d == 1)
        ends = np.flatnonzero(d == -1)
        thin = (ends - starts) <= max(2, h // 150)
        centres = (starts + ends - 1)[thin] / 2.0
        if len(centres) >= 2:
            gaps.append(np.diff(centres))
    if not gaps:
        return None
    g = np.concatenate(gaps)
    g = g[(g >= 4) & (g <= h / 10)]
    if len(g) < 4 * len(cols) // 10:
        return None
    hist = np.bincount(np.round(g).astype(int))
    mode = int(hist.argmax())
    near = g[np.abs(g - mode) <= 1.5]
    # Staff lines come in fives: a real spacing repeats a lot
    if len(near) < len(cols) // 2:
        return None
    return float(near.mean())


def _trim_sides(image: np.ndarray, margin: int) -> tuple[np.ndarray, int]:
    """Cuts blank paper off the left and right, keeping [margin] pixels beside the ink, so
    pieces cropped with different margins line up and the joined image is no wider than
    the music (homr scales the whole image to a fixed width)."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    ink = _ink(gray)
    cols = np.flatnonzero(ink.sum(axis=0) > max(2, ink.shape[0] // 200))
    if len(cols) == 0:
        return image, 0
    x0 = max(0, int(cols[0]) - margin)
    x1 = min(image.shape[1], int(cols[-1]) + 1 + margin)
    return image[:, x0:x1], x0


def stitch(images: list[np.ndarray]) -> tuple[np.ndarray, list[dict[str, Any]]]:
    """Stacks [images] (BGR) into one. Returns it and, per piece, where it went:
    {"top", "left", "width", "height", "scale"} in the joined image's pixels; a point
    (x, y) of a piece lands at (x * scale + left, y * scale + top)."""
    if not images:
        raise ValueError("No pieces to join")
    sizes = [staff_interline(im) for im in images]
    ref = next((s for s in sizes if s), None)
    scaled = []
    scales = []
    cut_left = []
    for im, size in zip(images, sizes):
        s = 1.0
        if ref and size:
            s = ref / size
            if abs(s - 1) <= SCALE_TOLERANCE:
                s = 1.0
            s = min(max(s, 1 / MAX_SCALE), MAX_SCALE)
        if s != 1.0:
            im = cv2.resize(im, (max(1, round(im.shape[1] * s)), max(1, round(im.shape[0] * s))),
                            interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
        im, x0 = _trim_sides(im, round(2 * (ref or 20)))
        scaled.append(im)
        scales.append(s)
        cut_left.append(x0)

    width = max(im.shape[1] for im in scaled)
    shrink = min(1.0, MAX_WIDTH / width)
    if shrink < 1.0:
        scaled = [cv2.resize(im, (max(1, round(im.shape[1] * shrink)), max(1, round(im.shape[0] * shrink))),
                             interpolation=cv2.INTER_AREA) for im in scaled]
        scales = [s * shrink for s in scales]
        cut_left = [x * shrink for x in cut_left]
        width = max(im.shape[1] for im in scaled)
    gap = round(16 * (ref or 20) * shrink)  # about four staff heights

    height = sum(im.shape[0] for im in scaled) + gap * (len(scaled) - 1)
    out = np.full((height, width, 3), 255, dtype=np.uint8)
    placed = []
    y = 0
    for im, s, x0 in zip(scaled, scales, cut_left):
        if im.ndim == 2:
            im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
        h, w = im.shape[:2]
        out[y : y + h, :w] = im[:, :, :3]
        # A point (x, y) of the original piece lands at (x * scale + left, y * scale + top)
        placed.append({"top": y, "left": -round(x0), "width": w, "height": h, "scale": s})
        y += h + gap
    return out, placed


def stitch_files(paths: list[str], out_path: str) -> dict[str, Any]:
    images = []
    for p in paths:
        im = cv2.imread(p, cv2.IMREAD_COLOR)
        if im is None:
            raise ValueError("Couldn't read " + p)
        images.append(im)
    joined, placed = stitch(images)
    cv2.imwrite(out_path, joined)
    return {"width": joined.shape[1], "height": joined.shape[0], "pieces": placed}
