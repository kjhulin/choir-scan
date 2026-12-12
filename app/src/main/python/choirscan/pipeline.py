"""Runs homr on a cropped excerpt with the staff layout the user picked.

Returns homr's MusicXML plus, for every recognised note, where it is on the
image and which bar/beat it falls on. Those positions are what lets the
lyrics found by OCR be attached to the right notes.
"""

from __future__ import annotations

import contextlib

import os
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Callable

from choirscan import compat  # noqa: F401  (must come before homr imports)

import homr.main as hm  # noqa: E402
from homr import staff_parsing  # noqa: E402
from homr.model import MultiStaff  # noqa: E402
from homr.music_xml_generator import XmlGeneratorArguments, generate_xml  # noqa: E402
from homr.segmentation.config import segnet_path_onnx  # noqa: E402
from homr.system_repair import repair_systems  # noqa: E402
from homr.transformer.configs import Config, default_config  # noqa: E402
from homr.transformer.vocabulary import EncodedSymbol  # noqa: E402

from choirscan import barlines, clefs, model_files, multirest, noteheads, strays, triplets  # noqa: E402

Progress = Callable[[str, float], None]


def required_models() -> list[dict[str, object]]:
    """The model files homr needs on the CPU, and where to download each one (model_files)."""
    from homr import number_recognition, staff_relations  # noqa: PLC0415

    paths = [
        segnet_path_onnx,
        default_config.filepaths.encoder_path,
        default_config.filepaths.decoder_path,
        staff_relations.model_path,  # groups staves into systems
        staff_relations.horizontal_model_path,  # joins broken pieces of a staff
        number_recognition.model_path,  # time signature numbers, multi-rest counts
    ]
    return [model_files.source(os.path.basename(p)) for p in paths]


Labels = list[list[str]]  # singers on each 5-line staff of one system, top to bottom


@dataclass
class StaffBox:
    """One staff object homr found, in input-image pixels. A grand staff counts as 2 lines of staves."""

    system: int
    top: float
    bottom: float
    left: float
    right: float
    staves: int  # 1, or 2 for a grand staff
    layout_index: int  # index of its first 5-line staff within its system
    slot: int = -1  # the part of homr's MusicXML this staff was read into; -1 if not read
    clefs: list[str] | None = None  # per 5-line staff: "treble", "bass" or "" (unsure); see _clef
    # How much the staff climbs or falls per pixel to the right on a tilted photo (dy/dx). The box
    # is the upright rectangle around the tilted staff, so it is taller than the staff by
    # |tilt| * width; the staff's own middle line runs through the box centre with this slope.
    tilt: float = 0.0


@dataclass
class NoteAnchor:
    part: int  # index of the part in homr's MusicXML (a slot)
    position: str  # homr voice slot: upper, upper2, lower, lower2
    system: int
    measure: int  # 0-based, counted across systems in that part
    onset: Fraction  # in whole notes from the start of the bar
    x: float
    y: float
    confidence: float = 1.0  # homr's certainty of the symbol (0-1), see decoder_inference
    # homr's top guesses per branch for unsure notes: {"rhythm"|"pitch"|"lift": [(token, prob)]}
    alternatives: dict | None = None


@dataclass
class Span:
    """Where one system's bars are in a slot's part: bars first..first+count-1."""

    first: int
    count: int


@dataclass
class Recognition:
    xml: ET.Element
    staffs: list[StaffBox] = field(default_factory=list)
    anchors: list[NoteAnchor] = field(default_factory=list)
    image_size: tuple[int, int] = (0, 0)
    # One slot per distinct staff role (e.g. "T B" sharing a staff, or "Solo"): the singers
    # on each of its 5-line staves. homr writes one MusicXML part per slot.
    slot_lines: list[Labels] = field(default_factory=list)
    # For every system, where its bars are in each slot that appears in it
    spans: list[dict[int, Span]] = field(default_factory=list)
    # For every system in [spans], its index among the systems detect() found
    live: list[int] = field(default_factory=list)
    triplets: int = 0  # bars whose triplets were set right from a printed "3"
    split_bars: int = 0  # barlines added where homr read two bars as one
    multirests: int = 0  # multi-measure rests set to the number printed over them
    joined_bars: int = 0  # bars split over a line break, joined into one

    @property
    def system_starts(self) -> list[int]:
        """First bar of each system in the per-voice score (systems laid end to end)."""
        out, t = [], 0
        for sp in self.spans:
            out.append(t)
            t += max((x.count for x in sp.values()), default=0)
        return out

    def global_measure(self, slot: int, system: int, measure: int) -> int | None:
        span = self.spans[system].get(slot) if system < len(self.spans) else None
        if span is None:
            return None
        return self.system_starts[system] + measure - span.first


def _regroup(multi_staffs: list[MultiStaff], staves_per_system: int) -> list[MultiStaff]:
    """Groups staff objects into systems with the number of 5-line staves the user said a system has.

    homr sometimes splits a system or merges two (mostly on photos), which then
    mixes up which staff is which voice. The user tells us the layout once, so
    we can group the staffs top to bottom ourselves. If the counts don't add up
    we keep homr's own grouping.
    """
    flat = sorted({id(s): s for m in multi_staffs for s in m.staffs}.values(), key=lambda s: s.min_y)
    groups: list[MultiStaff] = []
    current: list[Any] = []
    lines = 0
    for staff in flat:
        current.append(staff)
        lines += 2 if staff.is_grandstaff else 1
        if lines == staves_per_system:
            groups.append(MultiStaff(current, []))
            current, lines = [], 0
        elif lines > staves_per_system:
            return multi_staffs
    if current or not groups:
        return multi_staffs
    return groups


def _connected(a: Any, b: Any, gray: Any) -> bool:
    """Whether a vertical line joins staff a to staff b below it at their left edge: the
    system line (or bracket) that every system of more than one staff starts with."""
    top, bottom = int(a.max_y) + 2, int(b.min_y) - 2
    if bottom - top < 3:
        return True
    lo, hi = int(round(min(a.min_x, b.min_x))), int(round(max(a.min_x, b.min_x)))
    h, w = gray.shape[:2]
    best = 0.0
    for x in range(max(lo - 12, 0), min(hi + 16, w)):
        col = gray[max(top, 0):min(bottom, h), x]
        if len(col):
            best = max(best, float((col < 128).mean()))
    return best >= 0.85


def _barlines(staff: Any, gray: Any) -> list[float]:
    """x of the barlines of a staff: thin dark columns through all five lines."""
    import numpy as np  # noqa: PLC0415

    h, w = gray.shape[:2]
    top, bottom = int(staff.min_y) + 1, int(staff.max_y) - 1
    if staff.is_grandstaff:
        bottom = int(staff.min_y + (staff.max_y - staff.min_y) * 0.4)  # the upper staff
    left, right = max(int(staff.min_x), 0), min(int(staff.max_x), w)
    if bottom - top < 8 or right - left < 50:
        return []
    dark = (gray[top:bottom, left:right] < 128).mean(axis=0) >= 0.97
    xs: list[float] = []
    run: list[int] = []
    for x in np.nonzero(dark)[0]:
        if run and x != run[-1] + 1:
            if len(run) <= 12:
                xs.append(left + sum(run) / len(run))
            run = []
        run.append(int(x))
    if run and len(run) <= 12:
        xs.append(left + sum(run) / len(run))
    # Leave out the system's start line
    return [x for x in xs if x > staff.min_x + 30]


def _aligned(a: list[float], b: list[float]) -> bool:
    """Whether two staves' barlines line up, as they do within one system."""
    if len(a) < 2 or len(b) < 2:
        return False
    hits = sum(1 for x in a if any(abs(x - y) <= 6 for y in b))
    return hits >= 0.6 * max(len(a), len(b))


def _follow_lines(point: Any, slope: float, gray: Any, step: int, unit: float) -> int:
    """x where a staff's lines, followed from [point] in direction [step] (-1 left, +1
    right), end: the last column where most of them are still dark. Each line is
    tracked within a few pixels, as homr's line positions can be off by a pixel or two
    and photos tilt."""
    import math  # noqa: PLC0415

    h, w = gray.shape[:2]
    x0 = int(point.x)
    ys = [float(y) for y in point.y]
    need = math.ceil(0.8 * len(ys))
    reach = max(2, int(round(0.25 * unit)))
    best = x0
    miss = 0
    x = x0 + step
    while 0 <= x < w:
        dark = 0
        for i, y in enumerate(ys):
            guess = int(round(y + slope * step))
            lo, hi = max(guess - reach, 0), min(guess + reach + 1, h)
            if hi <= lo:
                continue
            col = gray[lo:hi, x]
            rows = [lo + k for k in range(len(col)) if col[k] < 128]
            if rows:
                dark += 1
                ys[i] = min(rows, key=lambda r: abs(r - guess))
            else:
                ys[i] = y + slope * step
        if dark >= need:
            best, miss = x, 0
        else:
            miss += 1
            if miss > 1.5 * unit:
                break
        x += step
    return best


def _extend(staff: Any, gray: Any) -> Any:
    """The staff, from where its lines really start to where they end.

    homr sometimes starts a staff a bar or so late (its line tracking loses the lines
    under a clef, key and busy first bar), or finds only the first bar of a system's
    staves, which drops music. The lines are followed from both ends of homr's staff
    while most of them stay dark.
    """
    grid = staff.grid
    first, last = grid[0], grid[-1]
    if not first.y:
        return staff
    unit = float(staff.average_unit_size) or 1.0
    # Tilt (photos), from the grid's ends
    slope = 0.0
    if last.x - first.x > 20 and len(last.y) == len(first.y):
        slope = sum(b - a for a, b in zip(first.y, last.y)) / len(first.y) / (last.x - first.x)
        if abs(slope) > 0.15:
            slope = 0.0
    left = _follow_lines(first, slope, gray, -1, unit)
    right = _follow_lines(last, slope, gray, 1, unit)
    if left >= first.x - 2 * unit:
        left = -1
    if right <= last.x + 2 * unit:
        right = -1
    if left < 0 and right < 0:
        return staff
    longer = staff.extend_to_x_range(left, right)
    longer.is_grandstaff = staff.is_grandstaff
    return longer


def _line_share(staff: Any, gray: Any) -> float:
    """Share of homr's staff-line points that sit on a line: a pixel clearly darker than the
    paper around it (lines can be light gray on a render). Real staves are near 1; a "staff"
    found in a block of text (a title, a credit line on a photo) is near 0."""
    h, w = gray.shape[:2]
    half = max(3, int(float(staff.average_unit_size) / 2))
    hits = total = 0
    for point in staff.grid:
        x = int(point.x)
        if not 0 <= x < w:
            continue
        for y in point.y:
            yy = int(round(y))
            total += 1
            paper = int(gray[max(yy - half, 0):min(yy + half + 1, h), x].max())
            if int(gray[max(yy - 2, 0):min(yy + 3, h), x].min()) < paper - 50:
                hits += 1
    return hits / total if total else 0.0


def _covered(a: Any, b: Any) -> bool:
    """Whether staff a's lines are all lines of staff b (a found twice), over most of a's width."""
    unit = float(a.average_unit_size) or 1.0
    ya, yb = a.grid[0].y, b.grid[0].y
    if len(ya) > len(yb) or a is b:
        return False
    # Compare where both are, at a's start
    if not all(any(abs(y - z) <= 0.5 * unit for z in yb) for y in ya) and not all(
        any(abs(y - z) <= 0.5 * unit for z in b.grid[-1].y) for y in a.grid[-1].y
    ):
        return False
    overlap = min(a.max_x, b.max_x) - max(a.min_x, b.min_x)
    return overlap >= 0.8 * (a.max_x - a.min_x)


def _extend_staves(multi_staffs: list[MultiStaff], image: Any) -> list[MultiStaff]:
    """Every staff over the full length of its lines (see _extend); a staff that then
    turns out to be part of another one, or that has no lines where homr put them
    (text read as a staff), is dropped."""
    import numpy as np  # noqa: PLC0415

    gray = np.asarray(image if image.ndim == 2 else image.mean(axis=2))
    groups = [[_extend(st, gray) for st in m.staffs if _line_share(st, gray) >= 0.4] for m in multi_staffs]
    flat = [st for g in groups for st in g]
    drop = set()
    for a in flat:
        for b in flat:
            if id(b) in drop or a is b:
                continue
            if _covered(a, b) and (len(a.grid[0].y) < len(b.grid[0].y) or (a.max_x - a.min_x) < (b.max_x - b.min_x)):
                drop.add(id(a))
                break
    out = []
    for m, g in zip(multi_staffs, groups):
        kept = [st for st in g if id(st) not in drop]
        if not kept:
            continue
        if len(kept) == len(m.staffs) and all(x is y for x, y in zip(kept, m.staffs)):
            out.append(m)
        else:
            out.append(MultiStaff(kept, m.connections, getattr(m, "certain", False)))
    return out


def _join_by_system_line(multi_staffs: list[MultiStaff], image: Any) -> list[MultiStaff]:
    """Groups staves into systems by what joins them on the page.

    Two staves one above the other are in the same system when a line joins them at
    their left edge (the system line or bracket) or when their barlines line up. homr
    groups staves by braces, brackets and barlines, but can leave a lone staff on top
    as a system of its own (a solo above the choir), or join a one-staff system (a
    soprano intro, a unison verse) to the system next to it.
    When nothing on the page joins any two staves (lines not visible, as on some
    photos), homr's grouping is kept if it has systems of several staves, else lone
    staves are grouped by the gaps between them.
    """
    import numpy as np  # noqa: PLC0415

    flat = sorted((s for m in multi_staffs for s in m.staffs), key=lambda s: s.min_y)
    gray = np.asarray(image if image.ndim == 2 else image.mean(axis=2))
    # homr pairs two lone staves close together into a grand staff even when nothing joins
    # them (Glory & Praise: a cantor's verse, one line under the other): those are two systems
    split = False
    out: list[Any] = []
    for st in flat:
        halves = st.split() if st.is_grandstaff else None
        # (two treble staves: a piano or a hymn's SA / TB pair has a bass staff, and on a photo
        # the brace joining a real pair can be too faint to find)
        if (halves and len(halves) == 2 and _clef(halves[0], gray) == _clef(halves[1], gray) == "treble"
                and not _connected(halves[0], halves[1], gray)):
            out.extend(halves)
            split = True
        else:
            out.append(st)
    flat = out
    if split:
        multi_staffs = [MultiStaff([st], []) for st in flat] if not any(len(m.staffs) > 1 for m in multi_staffs) else [
            MultiStaff([h for st in m.staffs for h in (_halves_if_split(st, flat))], m.connections) for m in multi_staffs]
    if len(flat) < 2:
        return multi_staffs
    bars = [_barlines(st, gray) for st in flat]
    linked = [_connected(a, b, gray) for a, b in zip(flat, flat[1:])]
    gaps = [b.min_y - a.max_y for a, b in zip(flat, flat[1:])]
    # Barlines that line up only join staves as close together as joined ones are (the
    # barlines of two systems one above the other can line up by chance)
    joined_gaps = sorted(g for g, ok in zip(gaps, linked) if ok)
    near = joined_gaps[len(joined_gaps) // 2] * 1.15 if joined_gaps else float("inf")
    # homr's staff relation model (homr main) is sure these staves are one system: the system
    # line of a photo can be too faint to find (Deck the Hall: the last SATB pair). Barlines
    # that clearly don't line up still win (Shepherd's Carol: a solo pair above the choir)
    certain = {
        (id(a), id(b))
        for m in multi_staffs
        if getattr(m, "certain", False)
        for a, b in zip(m.staffs, m.staffs[1:])
    }
    same = [
        ok or (_aligned(bars[i], bars[i + 1]) and gaps[i] <= near) or ((id(flat[i]), id(flat[i + 1])) in certain and not _apart(bars[i], bars[i + 1]))
        for i, ok in enumerate(linked)
    ]
    if not any(same):
        if any(len(m.staffs) > 1 for m in multi_staffs):
            return multi_staffs
        # Barlines that clearly don't line up (several on each staff) mean separate systems:
        # a melody page (a hymnal's tunes, chants), where every staff is a system of its own
        if any(_apart(a, b) for a, b in zip(bars, bars[1:])):
            return [MultiStaff([st], []) for st in flat]
        return _group_by_gaps(multi_staffs)
    systems: list[list[Any]] = [[flat[0]]]
    for joined, staff in zip(same, flat[1:]):
        if joined:
            systems[-1].append(staff)
        else:
            systems.append([staff])
    homr = [sorted(m.staffs, key=lambda s: s.min_y) for m in sorted(multi_staffs, key=lambda m: min(s.min_y for s in m.staffs))]
    if [[id(s) for s in g] for g in systems] == [[id(s) for s in g] for g in homr]:
        return multi_staffs
    return [MultiStaff(st, []) for st in systems]


def _apart(a: Any, b: Any) -> bool:
    """Two staves' barlines clearly don't line up (several on each): separate systems."""
    return len(a) >= 2 and len(b) >= 2 and not _aligned(a, b)


def _halves_if_split(staff: Any, flat: list[Any]) -> list[Any]:
    """The staff, or its two halves when _join_by_system_line split it."""
    if any(h is staff for h in flat):
        return [staff]
    return [h for h in flat if staff.min_y <= h.min_y and h.max_y <= staff.max_y]


def _group_by_gaps(multi_staffs: list[MultiStaff]) -> list[MultiStaff]:
    """Groups lone staves into systems by the space between them.

    homr joins the staves of a system by the brace or bracket and the barlines through
    them. When it found none (every staff alone), the bigger gaps between staves are the
    breaks between systems. If all gaps are about equal, it is one system.
    """
    flat = sorted((s for m in multi_staffs for s in m.staffs), key=lambda s: s.min_y)
    gaps = [b.min_y - a.max_y for a, b in zip(flat, flat[1:])]
    if not gaps:
        return multi_staffs
    lo, hi = min(gaps), max(gaps)
    height = sorted(s.max_y - s.min_y for s in flat)[len(flat) // 2]
    if hi - lo < 0.5 * height:
        # Evenly spaced lone staves with nothing joining them: one-staff systems (a melody)
        return [MultiStaff([st], []) for st in flat]
    cut = (lo + hi) / 2
    groups: list[MultiStaff] = []
    current = [flat[0]]
    for gap, staff in zip(gaps, flat[1:]):
        if gap > cut:
            groups.append(MultiStaff(current, []))
            current = []
        current.append(staff)
    groups.append(MultiStaff(current, []))
    return groups


def _bars_and_onsets(symbols: list[Any]) -> list[tuple[Any, int, int, Fraction]]:
    """(symbol, system, measure, onset) for every note symbol, mirroring how homr writes the XML:
    the same chord groups with the same start times (homr.music_xml.tokens.group_into_chords),
    so the notes of a chord share one onset and each voice slot waits for its previous note."""
    from homr.music_xml.tokens import group_into_chords  # noqa: PLC0415

    result = []
    system = 0
    measure = 0
    has_content = False
    for g in group_into_chords(symbols):
        s = g.symbols[0]
        r = s.rhythm
        if r == "newline":
            system += 1
            if any(multirest.is_joined(x) for x in g.symbols):
                continue  # a bar split over the line break goes on
            if has_content:
                measure += 1
                has_content = False
            continue
        if "barline" in r or "repeat" in r:
            if has_content:
                measure += 1
                has_content = False
            continue
        if r.startswith(("note", "rest")):
            has_content = True
            if len(g.symbols) == 1 and multirest.rest_bars(r) > 1:
                measure += multirest.rest_bars(r) - 1
                continue
            for x in g.symbols:
                if x.rhythm.startswith("note"):
                    result.append((x, system, measure, g.start))
        elif r.startswith(("measureRest", "multirest")):
            has_content = True
    return result


def _generate_xml(voices: list[list[Any]]) -> ET.Element:
    """homr's MusicXML, with each note keeping homr's voice slot (upper, upper2, lower, lower2)
    in a "homr-position" attribute (and how sure homr was of it in "homr-conf"). homr doesn't
    write them; we need them because homr's timeline can go wrong when a staff has two voices
    (stems up and stems down), and the slot says which notes belong together (see
    rhythm.repack). app._write removes them."""
    from homr.music_xml import writer  # noqa: PLC0415

    writer.KEEP_MODEL_ATTRIBUTES = True
    try:
        root = generate_xml(XmlGeneratorArguments(False, None, None), voices, "")
    finally:
        writer.KEEP_MODEL_ATTRIBUTES = False
    # homr notes each note's image position in a comment; positions.json has them already,
    # and our code walks the children of notes expecting elements only
    for parent in root.iter():
        for child in [c for c in parent if c.tag is ET.Comment]:
            parent.remove(child)
    return root


_detected: dict[str, tuple[float, Any]] = {}  # image path -> (mtime, detection or None), reused by recognize

# homr's errors for an image without music (a cover page, a page of notes)
_NO_MUSIC = ("No staffs found", "No noteheads or clefs found")

PageView = Callable[..., None]  # (page index, systems as page-pixel boxes, **details)


@dataclass
class Page:
    """One page of a section joined from several (see choirscan/stitch.py). Each page is read
    on its own, which is much faster than the joined image (homr's staff detection compares
    every symbol with every other), and results are moved to the joined image: a point (x, y)
    of the page lands at (x * scale + left, y * scale + top)."""

    path: str
    left: float = 0.0
    top: float = 0.0
    scale: float = 1.0

    def place(self, to_page: Any) -> Any:
        def mapping(point: tuple[float, float]) -> tuple[float, float]:
            x, y = to_page(point)
            return x * self.scale + self.left, y * self.scale + self.top

        return mapping


def _config() -> Any:
    return hm.ProcessingConfig(
        enable_debug=False,
        enable_cache=False,
        write_staff_positions=False,
        read_staff_positions=False,
        selected_staff=-1,
        transformer_use_gpu=False,
        segnet_use_gpu=False,
        coreml_encoder=False,
        title_detection=False,
    )


@contextlib.contextmanager
def _staff_progress(progress: Any, stage: str, start: float, span: float) -> Any:
    """Moves the progress bar from [start] across [span] while the staff finder works through a page
    (about 48 s on a phone, which looked frozen when the bar sat still)."""
    from choirscan import compat  # noqa: PLC0415

    last = [-1.0]

    def tick(f: float) -> None:
        if f - last[0] >= 0.02:  # a step every 2% at most
            last[0] = f
            progress(stage, start + span * f)

    compat.segnet_progress = tick if progress is not None else None
    try:
        yield
    finally:
        compat.segnet_progress = None


def _detect(image_path: str, keep: set[str] | None = None) -> tuple[list[MultiStaff], Any, Any, Any] | None:
    """homr's staff detection for one image, cached for recognize(); None if it has no music.

    The image homr worked on is kept PNG-compressed, so the pages of a long score can all
    stay cached (a few MB each instead of tens). [keep] names the images to keep cached
    besides this one; the rest are dropped.
    """
    import cv2  # noqa: PLC0415

    mtime = os.path.getmtime(image_path)
    hit = _detected.get(image_path)
    for path in list(_detected):
        if path != image_path and (keep is None or path not in keep):
            del _detected[path]
    if hit is not None and hit[0] == mtime:
        if hit[1] is None:
            return None
        multi_staffs, png, debug, to_input = hit[1]
        return multi_staffs, cv2.imdecode(png, cv2.IMREAD_UNCHANGED), debug, to_input
    try:
        multi_staffs, image, debug, _title, _n, to_input = hm.detect_staffs_in_image(image_path, _config())
    except Exception as e:  # noqa: BLE001
        if str(e) in _NO_MUSIC:
            _detected[image_path] = (mtime, None)
            return None
        raise
    multi_staffs = repair_systems(debug, multi_staffs)
    multi_staffs = _extend_staves(multi_staffs, image)
    multi_staffs = _join_by_system_line(multi_staffs, image)
    debug.original_image = None  # only drawn on with debugging on
    _detected[image_path] = (mtime, (multi_staffs, cv2.imencode(".png", image)[1], debug, to_input))
    return multi_staffs, image, debug, to_input


def _set_staffs(image_path: str, multi_staffs: list[MultiStaff]) -> None:
    mtime, det = _detected[image_path]
    _detected[image_path] = (mtime, (multi_staffs, *det[1:]))


def detect(
    image_path: str,
    staves_per_system: int = 0,
    pages: list[Page] | None = None,
    progress: Progress | None = None,
    view: PageView | None = None,
) -> list[list[StaffBox]]:
    """Finds the systems and staves on the image (the fast first step, no notes yet).

    With staves_per_system > 0 the staves are grouped into systems of that many 5-line
    staves (homr's own grouping can split or merge systems on photos).
    With [pages], image_path is their joined image: each page is read on its own and the
    boxes are given in the joined image's pixels. Pages without music are left out.
    [view] is shown each page's systems as they are found (in the page's pixels).
    """
    pages = pages or [Page(image_path)]
    keep = {p.path for p in pages}
    # Pages after the first that still need homr's staff finder: their model runs overlap
    # the previous page's Python work (compat.prefetch_pages)
    compat.prefetch_pages([p.path for p in pages[1:] if not _is_cached(p.path)])
    try:
        return _detect_pages(pages, keep, staves_per_system, progress, view)
    finally:
        compat.prefetch_pages([])


def _is_cached(path: str) -> bool:
    hit = _detected.get(path)
    return hit is not None and hit[0] == os.path.getmtime(path)


def _detect_pages(
    pages: list[Page], keep: set[str], staves_per_system: int, progress: Progress | None, view: PageView | None
) -> list[list[StaffBox]]:
    out: list[list[StaffBox]] = []
    n = len(pages)
    for i, page in enumerate(pages):
        stage = f"Finding staves on page {i + 1} of {n}" if n > 1 else "Finding staves"
        if progress is not None:
            progress(stage, 0.05 + 0.9 * i / n)
        if view is not None:
            view(i, [], working=True)
        started = time.perf_counter()
        with _staff_progress(progress, stage, 0.05 + 0.9 * i / n, 0.9 * 0.85 / n):
            found = _detect(page.path, keep)
        print(f"choirscan: staves on page {i + 1}/{n} took {time.perf_counter() - started:.1f} s", file=sys.stderr)
        if found is None:
            if view is not None:
                view(i, [], skipped=True)
            continue
        multi_staffs, image, _debug, to_input = found
        if staves_per_system > 0:
            multi_staffs = _regroup(multi_staffs, staves_per_system)
            _set_staffs(page.path, multi_staffs)
        if view is not None:
            view(i, _boxes(multi_staffs, to_input))
        boxes = _boxes(multi_staffs, page.place(to_input), len(out))
        _add_clefs(boxes, multi_staffs, image)
        out.extend(boxes)
    if not out:
        raise ValueError("No staffs found")
    return out


def _clef(staff: Any, gray: Any) -> str:
    """The clef where a 5-line staff starts, from its shape: a treble clef reaches well above
    the top line and below the bottom line; a bass clef stays inside the staff. "" if unsure."""
    h, w = gray.shape[:2]
    u = float(staff.average_unit_size) or 1.0
    ys = list(staff.grid[0].y)
    top, bottom = int(round(ys[0])), int(round(ys[-1]))
    x0 = int(staff.min_x)
    xa, xb = max(x0 + int(0.3 * u), 0), min(x0 + int(4 * u), w)
    y0, y1 = max(top - int(4 * u), 0), min(bottom + int(4 * u), h)
    if xb - xa < 3 or y1 - y0 < 5:
        return ""
    ink = gray[y0:y1, xa:xb] < 128
    # A system's bracket or start line runs through the whole window: not the clef
    m = max(int(u), 1)
    ink[:, ink[:m].any(axis=0) & ink[-m:].any(axis=0)] = False
    ink[ink.mean(axis=1) > 0.7] = False  # the staff lines
    rows = ink.any(axis=1)

    def reach(start: int, step: int) -> float:
        """How far ink runs on from the staff's edge, in staff spaces (gaps up to 2 px)."""
        n = gap = 0
        y = start
        while 0 <= y < len(rows):
            if rows[y]:
                n += 1 + gap
                gap = 0
            else:
                gap += 1
                if gap > 2:
                    break
            y += step
        return n / u

    above, below = reach(top - y0 - 2, -1), reach(bottom - y0 + 2, 1)
    if below < 0.6:
        return "bass"
    if below >= 1.0 and above >= 0.8:
        return "treble"
    return ""


def _add_clefs(boxes: list[list[StaffBox]], multi_staffs: list[MultiStaff], image: Any) -> None:
    """Sets each box's clefs, from the page image homr read (boxes in the same order)."""
    import numpy as np  # noqa: PLC0415

    try:
        gray = np.asarray(image if image.ndim == 2 else image.mean(axis=2))
        for row, m in zip(boxes, multi_staffs):
            for box, staff in zip(row, sorted(m.staffs, key=lambda st: st.min_y)):
                parts = (staff.split() or (staff,)) if staff.is_grandstaff else (staff,)
                box.clefs = [_clef(p, gray) for p in parts]
    except Exception:  # noqa: BLE001  (clefs are a hint; never fail detection over them)
        pass


def _tilt(staff: Any, to_input: Any) -> float:
    """Slope (dy/dx, input pixels) of a staff's middle, from homr's staff grid; 0 if unknown."""
    try:
        pts = [to_input((float(p.x), float(sum(p.y) / len(p.y)))) for p in staff.grid]
    except Exception:  # noqa: BLE001
        return 0.0
    if len(pts) < 2:
        return 0.0
    mx = sum(x for x, _ in pts) / len(pts)
    my = sum(y for _, y in pts) / len(pts)
    sxx = sum((x - mx) ** 2 for x, _ in pts)
    if sxx <= 0:
        return 0.0
    slope = sum((x - mx) * (y - my) for x, y in pts) / sxx
    return slope if abs(slope) < 0.2 else 0.0


def _boxes(multi_staffs: list[MultiStaff], to_input: Any, first_system: int = 0) -> list[list[StaffBox]]:
    out = []
    for sys_index, m in enumerate(multi_staffs, first_system):
        row = []
        line = 0
        for staff in sorted(m.staffs, key=lambda st: st.min_y):
            x0, y0 = to_input((float(staff.min_x), float(staff.min_y)))
            x1, y1 = to_input((float(staff.max_x), float(staff.max_y)))
            n = 2 if staff.is_grandstaff else 1
            row.append(StaffBox(sys_index, y0, y1, x0, x1, n, line, tilt=_tilt(staff, to_input)))
            line += n
        out.append(row)
    return out


def _slot_order(keys_by_system: list[list[tuple]]) -> list[tuple]:
    """All distinct staff roles, top to bottom: each system's order is kept, and a role
    seen for the first time goes right after the role above it in that system."""
    order: list[tuple] = []
    for keys in keys_by_system:
        prev = -1
        for k in keys:
            if k in order:
                prev = order.index(k)
            else:
                order.insert(prev + 1, k)
                prev += 1
    return order


def _measures_by_system(symbols: list[Any]) -> list[int]:
    """Bars in each system of one slot's symbols, counted the way homr writes the XML."""
    counts: list[int] = []
    current = 0
    has_content = False
    for s in symbols:
        r = s.rhythm
        if r == "newline":
            if has_content and not multirest.is_joined(s):
                current += 1
                has_content = False
            counts.append(current)
            current = 0
        elif "barline" in r or "repeat" in r:
            if has_content:
                current += 1
                has_content = False
        elif r.startswith(("note", "rest", "measureRest", "multirest")):
            has_content = True
            current += multirest.rest_bars(r) - 1
    if has_content:
        current += 1
    if current or not counts:
        counts.append(current)
    return counts


def _split_sung_grand_staves(multi_staffs: list[MultiStaff], labels: list[Labels]) -> list[MultiStaff]:
    """Two braced staves homr took for a piano grand staff but labelled as singers (a soprano
    and an alto staff, or a hymn's SA and TB staves, joined by a brace) are read as two staves:
    read as a grand staff, notes drift between the staves and voices."""
    from choirscan.staffmap import KEYBOARD_CODES  # noqa: PLC0415

    out = []
    for m, sys_labels in zip(multi_staffs, labels):
        staffs, line, changed = [], 0, False
        for staff in sorted(m.staffs, key=lambda st: st.min_y):
            if staff.is_grandstaff:
                pair = sys_labels[line:line + 2]
                # Singers on both staves (S / A, or a hymn's SA / TB): homr reads each staff on its
                # own far better than the pair as a piano grand staff (public scoreboard
                # 2026-12-08: bars right 97.4% -> 98.9%). Piano staves stay a grand staff.
                sung = len(pair) == 2 and all(x and not set(x) & KEYBOARD_CODES for x in pair)
                parts = staff.split() if sung and pair[0] != pair[1] else None
                if parts is not None:
                    staffs.extend(parts)
                    changed = True
                else:
                    staffs.append(staff)
                line += 2
            else:
                staffs.append(staff)
                line += 1
        out.append(MultiStaff(staffs, m.connections) if changed else m)
    out.extend(multi_staffs[len(out):])
    return out


def recognize(
    image_path: str,
    labels: list[Labels],
    progress: Progress | None = None,
    pages: list[Page] | None = None,
    view: PageView | None = None,
    words: list[dict[str, Any]] | None = None,
) -> Recognition:
    """Reads the notes of every labelled staff.

    `labels` gives, per system, the singers on each 5-line staff (an empty list for a staff
    to skip). The systems must be the ones detect() found last for this image. Staves
    with the same singers are read into the same MusicXML part (a slot), so a system can
    add a solo staff, or put tenors and basses on one staff where the next system has two.
    """

    def report(stage: str, fraction: float) -> None:
        if progress is not None:
            progress(stage, fraction)

    report("Finding staves", 0.05)
    pages = pages or [Page(image_path)]
    keep = {p.path for p in pages}
    # Each page with music: its staff objects, and its systems' range in the whole section
    read_pages: list[tuple[int, Page, list[MultiStaff], Any, range]] = []
    systems: list[list[StaffBox]] = []
    for i, page in enumerate(pages):
        with _staff_progress(progress, "Finding staves", 0.05 + 0.1 * i / len(pages), 0.1 * 0.85 / len(pages)):
            found = _detect(page.path, keep)
        if found is None:
            continue
        page_staffs, page_image, _debug, page_to_input = found
        first = len(systems)
        page_staffs = _split_sung_grand_staves(page_staffs, labels[first:])
        page_boxes = _boxes(page_staffs, page.place(page_to_input), first)
        _add_clefs(page_boxes, page_staffs, page_image)
        systems.extend(page_boxes)
        read_pages.append((i, page, page_staffs, page_to_input, range(first, len(systems))))
    if len(labels) != len(systems):
        raise ValueError(f"{len(labels)} systems labelled but {len(systems)} found")

    # The role of each staff object: the singers of each of its 5-line staves
    keys_by_system: list[list[tuple]] = []
    for row, sys_labels in zip(systems, labels):
        if sum(b.staves for b in row) != len(sys_labels):
            raise ValueError("The staves of a system changed since they were found")
        keys = []
        for b in row:
            key = tuple(tuple(sys_labels[b.layout_index + i]) for i in range(b.staves))
            keys.append(key)
        keys_by_system.append(keys)
    read = [[k for k in keys if any(k)] for keys in keys_by_system]
    slots = _slot_order(read)

    rec = Recognition(xml=ET.Element("score-partwise"))
    rec.slot_lines = [[list(line) for line in k] for k in slots]
    import cv2  # noqa: PLC0415

    img = cv2.imread(image_path)
    if img is not None:
        rec.image_size = (int(img.shape[1]), int(img.shape[0]))

    # Read every staff that has singers, page by page, slot by slot like homr does
    total = sum(len(r) for r in read)
    done = 0
    transformer_config = Config()
    transformer_config.use_gpu_inference = False
    results: dict[tuple[int, int], list[Any]] = {}  # (system, slot) -> symbols
    for page_index, page, page_staffs, page_to_input, span in read_pages:
        found = _detect(page.path, keep)  # cached: the page image, decoded once per page
        assert found is not None
        _, image, debug, _ = found
        regions = staff_parsing.StaffRegions(page_staffs)
        on_page = _boxes(page_staffs, page_to_input) if view is not None else []
        to_input = page.place(page_to_input)
        for local, sys_index in enumerate(span):
            keys = keys_by_system[sys_index]
            staff_objs = sorted(page_staffs[local].staffs, key=lambda st: st.min_y)
            for k, (staff, key, box) in enumerate(zip(staff_objs, keys, systems[sys_index])):
                if not any(key):
                    continue
                where = f" (page {page_index + 1})" if len(pages) > 1 else ""
                report(f"Reading staff {done + 1} of {total}{where}", 0.15 + 0.75 * done / max(total, 1))
                if view is not None:
                    view(page_index, on_page, active=[local, k])
                symbols = staff_parsing.parse_staff_image(
                    debug, done, staff, image, regions, transformer_config, to_input
                )
                # Each note onto its notehead (the model's attention only points near it)
                (x0, _), (x1, _) = to_input((0.0, 0.0)), to_input((1.0, 0.0))
                noteheads.snap(
                    symbols,
                    [(*to_input(note.center), note.position) for note in staff.get_notes()],
                    float(staff.average_unit_size) * abs(x1 - x0),
                    staff.is_grandstaff,
                )
                done += 1
                box.slot = slots.index(key)
                # A treble clef homr read as a C or F clef (tilted or shaded photos)
                if box.staves == 1 and box.clefs:
                    symbols, _ = clefs.fix_first_clef(symbols, box.clefs[0])
                # Multi-measure rests: as many bars as the number printed over them
                symbols, fixed = multirest.fix_counts(symbols, box.top, box.left, box.right, words or [])
                rec.multirests += fixed
                if symbols:
                    results[(sys_index, box.slot)] = symbols
        del image
    for row in systems:
        rec.staffs.extend(row)

    # One part per slot; a system without that slot gets bar rests like its other staves
    voices: list[list[Any]] = []
    live = [s for s in range(len(systems)) if any((s, k) in results for k in range(len(slots)))]
    for k in range(len(slots)):
        grand = len(slots[k]) == 2
        line: list[Any] = []
        for s in live:
            symbols = results.get((s, k))
            if symbols is None:
                shown = next(results[(s, j)] for j in range(len(slots)) if (s, j) in results)
                symbols = multirest.rests_like(shown, grand)
            line.extend(symbols)
            line.append(EncodedSymbol("newline"))
        voices.append(staff_parsing._clean_up_voice(line))
    # Notes homr put on the wrong staff, barlines it missed (two bars read as one), then triplets marked with a printed "3"
    # (found by OCR) that homr read wrong
    marks = triplets.marks_from_words(words or [])
    for k, symbols in enumerate(voices):
        symbols, _ = strays.move_strays(symbols)
        symbols, split = barlines.split_long_bars(symbols)
        rec.split_bars += split
        voices[k], restored = triplets.mark_triplets(symbols, marks)
        rec.triplets += restored

    # A bar that ends one line and finishes at the start of the next is one bar
    rec.joined_bars = multirest.join_split_bars(voices)

    report("Writing notes", 0.92)
    rec.xml = _generate_xml(voices)

    # Where each system's bars are in each slot
    per_slot = [_measures_by_system(v) for v in voices]
    rec.spans = []
    for i, s in enumerate(live):
        spans = {}
        for k in range(len(slots)):
            counts = per_slot[k]
            if i < len(counts) and (s, k) in results:
                spans[k] = Span(sum(counts[:i]), counts[i])
        rec.spans.append(spans)
    # Renumber systems to the live ones
    renumber = {s: i for i, s in enumerate(live)}
    rec.live = list(live)
    for b in rec.staffs:
        b.system = renumber.get(b.system, -1)
    rec.staffs = [b for b in rec.staffs if b.system >= 0]

    for k, symbols in enumerate(voices):
        for sym, system, measure, onset in _bars_and_onsets(symbols):
            coords = getattr(sym, "image_coordinates", None)
            if coords is None:
                continue
            rec.anchors.append(
                NoteAnchor(
                    k, sym.position, system, measure, onset, float(coords[0]), float(coords[1]),
                    float(getattr(sym, "confidence", 1.0)),
                    getattr(sym, "alternatives", None),
                )
            )
    report("Recognised", 1.0)
    return rec
