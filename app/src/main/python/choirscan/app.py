"""Entry points called from the Android app (Kotlin, via Chaquopy).

All arguments and results are plain strings/JSON so the Kotlin side stays simple.
"""

from __future__ import annotations

import copy
import json
import os
import traceback
import xml.etree.ElementTree as ET
from typing import Any

_installed = False


def _ensure_onnxruntime() -> None:
    """On the phone there is no onnxruntime package. Register the bridge module under that
    name before anything imports homr; setup() connects it to the Kotlin side."""
    try:
        import onnxruntime  # noqa: F401, PLC0415
    except ImportError:
        import sys  # noqa: PLC0415

        from choirscan import ort_bridge  # noqa: PLC0415

        sys.modules["onnxruntime"] = ort_bridge


_ensure_onnxruntime()


def setup(models_dir: str, bridge: Any = None) -> None:
    """Points homr at the downloaded models and, on the phone, at the ONNX Runtime bridge."""
    global _installed
    if bridge is not None and not _installed:
        from choirscan import ort_bridge  # noqa: PLC0415

        ort_bridge.install(bridge, models_dir)
        _installed = True
    _use_models_dir(models_dir)


def _use_models_dir(models_dir: str) -> None:
    """homr looks for its models next to its own code; point it at models_dir instead."""
    from choirscan import compat  # noqa: F401, PLC0415
    import homr.segmentation.config as seg_config  # noqa: PLC0415
    import homr.segmentation.inference_segnet as segnet  # noqa: PLC0415
    import homr.transformer.configs as tr_config  # noqa: PLC0415

    def moved(path: str) -> str:
        return os.path.join(models_dir, os.path.basename(path))

    for module in (seg_config, segnet):
        module.segnet_path_onnx = moved(seg_config.segnet_path_onnx)
        module.segnet_path_onnx_fp16 = moved(seg_config.segnet_path_onnx_fp16)

    if not getattr(tr_config.FilePaths, "_choirscan_moved", False):
        original_init = tr_config.FilePaths.__init__

        def init(self: object) -> None:
            original_init(self)
            for attr in ("encoder_path", "decoder_path", "encoder_path_fp16", "decoder_path_fp16"):
                setattr(self, attr, moved(getattr(self, attr)))

        tr_config.FilePaths.__init__ = init  # type: ignore[method-assign]
        tr_config.FilePaths._choirscan_moved = True  # type: ignore[attr-defined]
    tr_config.default_config.filepaths = tr_config.FilePaths()

    # Staff grouping and number reading; their loaders take the path as a default argument
    from homr import number_recognition, staff_relations  # noqa: PLC0415

    staff_relations.model_path = moved(staff_relations.model_path)
    staff_relations.horizontal_model_path = moved(staff_relations.horizontal_model_path)
    staff_relations.get_model.__defaults__ = (staff_relations.model_path,)
    staff_relations.StaffRelationModel.__init__.__defaults__ = (staff_relations.model_path,)
    number_recognition.model_path = moved(number_recognition.model_path)
    number_recognition.NumberReader.__init__.__defaults__ = (number_recognition.model_path,)
    number_recognition._reader = None  # loaded again from the moved path


def required_models_json() -> str:
    """Names and URLs only; doesn't need the models or the bridge."""
    from choirscan.pipeline import required_models  # noqa: PLC0415

    return json.dumps(required_models())


def _write(score: ET.Element, path: str) -> None:
    if any("homr-position" in n.attrib or "homr-conf" in n.attrib for n in score.iter("note")) or any(
        "read" in t.attrib for t in score.iter("time")
    ):
        # Ours, not MusicXML (pipeline._generate_xml, meter); the reader still needs it in memory
        score = copy.deepcopy(score)
        for note in score.iter("note"):
            note.attrib.pop("homr-position", None)
            note.attrib.pop("homr-conf", None)
        for t in score.iter("time"):
            t.attrib.pop("read", None)
    ET.indent(score)
    with open(path, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        f.write(
            '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
            '"http://www.musicxml.org/dtds/partwise.dtd">\n'
        )
        f.write(ET.tostring(score, encoding="unicode"))


def _summary(score: ET.Element) -> list[dict[str, Any]]:
    names = {sp.get("id"): sp.findtext("part-name") for sp in score.iter("score-part")}
    codes = {sp.get("id"): sp.findtext("part-abbreviation") for sp in score.iter("score-part")}
    out = []
    for p in score.findall("part"):
        notes = [n for n in p.iter("note") if n.find("rest") is None]
        out.append(
            {
                "id": p.get("id"),
                "name": names.get(p.get("id"), ""),
                "code": codes.get(p.get("id")) or "",
                "notes": len(notes),
                "lyrics": sum(1 for n in notes if n.find("lyric") is not None),
            }
        )
    return out


def _pages(layout: dict[str, Any]) -> Any:
    """The pages a joined image was made of: layout["pages"] = [{"path", "left", "top", "scale"}]."""
    from choirscan.pipeline import Page  # noqa: PLC0415

    pages = layout.get("pages")
    if not pages:
        return None
    return [Page(p["path"], float(p.get("left", 0)), float(p.get("top", 0)), float(p.get("scale", 1))) for p in pages]


def _view(progress: Any) -> Any:
    """Passes each page's staves to the app's progress screen (progress.page), if it has one."""
    if progress is None or not hasattr(progress, "page"):
        return None

    def view(index: int, systems: list[Any], working: bool = False, skipped: bool = False,
             active: list[int] | None = None) -> None:
        boxes = [[[b.left, b.top, b.right, b.bottom] for b in row] for row in systems]
        progress.page(int(index), json.dumps(
            {"systems": boxes, "working": working, "skipped": skipped, "active": active or []}
        ))

    return view


def detect(image_path: str, layout_json: str, words_json: str = "", progress: Any = None) -> str:
    """Finds the systems and staves on a cropped image and guesses who sings on each.

    layout_json: {"staves": [...]} the user's last layout, used for the guess when it fits;
                 {"staves": [...], "fixed": true} groups the staves into systems of that size.
                 "pages": [{"path", "left", "top", "scale"}] when image_path joins several
                 pages: each is read on its own (pages without music are skipped).
    words_json:  OCR words as for recognize(); part names printed left of a staff
                 ("Soprano", "T. B.", "Solo", "Piano") override the guess for that staff.
    Returns {"ok", "image": [w, h], "systems": [[{"top","bottom","left","right","lines"}]],
             "labels": [[[codes] per 5-line staff] per system]}.
    """
    try:
        from choirscan.pipeline import detect as find  # noqa: PLC0415
        from choirscan.staffmap import has_lyrics, label_systems, names_from_words, treble_pairs  # noqa: PLC0415

        layout = json.loads(layout_json) if layout_json else {}
        preferred = layout.get("staves")
        def report(stage: str, fraction: float) -> None:
            if progress is not None:
                progress.update(stage, float(fraction))

        systems = find(
            image_path, len(preferred) if layout.get("fixed") and preferred else 0,
            _pages(layout), report, _view(progress),
        )
        rows = [[b.staves for b in row] for row in systems]
        words = json.loads(words_json) if words_json else []
        boxes = [[(b.top, b.bottom, b.left, b.right, b.staves) for b in row] for row in systems]
        names = names_from_words(boxes, words) if words else [[None] * sum(r) for r in rows]
        if layout.get("fixed") and preferred:
            # The same layout on every system with its staff count, printed names aside
            names = [
                [list(x) for x in preferred] if sum(r) == len(preferred) and not any(n is not None for n in nm) else nm
                for r, nm in zip(rows, names)
            ]
        labels = label_systems(
            rows, names, preferred,
            has_lyrics(boxes, words) if words else None,
            treble_pairs([[b.clefs for b in row] for row in systems]),
            [[c for b in row for c in (b.clefs or [""] * b.staves)] for row in systems],
        )
        return json.dumps(
            {
                "ok": True,
                "systems": [
                    [
                        {"top": b.top, "bottom": b.bottom, "left": b.left, "right": b.right, "lines": b.staves}
                        for b in row
                    ]
                    for row in systems
                ],
                "labels": labels,
            }
        )
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()})


def recognize(image_path: str, layout_json: str, words_json: str, out_dir: str, progress: Any = None) -> str:
    """Runs recognition on a cropped image.

    layout_json: {"systems": [[["S"], ["A"], ["T", "B"]], ...]}  who sings on every 5-line
                 staff of every system found by detect(), top to bottom; [] skips a staff.
                 Or {"staves": [["S"], ["A"], ["T"], ["B"]]}: the same layout in every system.
                 "pages" as for detect() when image_path joins several pages.
    words_json:  [{"text", "left", "top", "right", "bottom"}] from OCR, in image pixels.
    Writes out_dir/full.musicxml (one part per voice, all bars) and returns a JSON summary.
    """
    try:
        from choirscan.lyrics import attach_lyrics  # noqa: PLC0415
        from choirscan.pipeline import detect as find  # noqa: PLC0415
        from choirscan.pipeline import recognize as run  # noqa: PLC0415
        from choirscan.voices import build_mapped, measure_count  # noqa: PLC0415

        layout = json.loads(layout_json)
        words = json.loads(words_json) if words_json else []

        def report(stage: str, fraction: float) -> None:
            if progress is not None:
                progress.update(stage, float(fraction))

        warnings: list[str] = []
        if "systems" in layout:
            labels = layout["systems"]
        else:
            staves = layout["staves"]
            systems = find(image_path, len(staves), _pages(layout))
            labels = []
            for row in systems:
                lines = sum(b.staves for b in row)
                if lines != len(staves):
                    warnings.append(
                        f"Expected {len(staves)} staves per system but read {lines}; voices may be mixed up."
                    )
                labels.append([list(staves[i]) if i < len(staves) else [] for i in range(lines)])
        rec = run(image_path, labels, report, _pages(layout), _view(progress), words)
        os.makedirs(out_dir, exist_ok=True)
        _write(rec.xml, os.path.join(out_dir, "homr.musicxml"))
        from choirscan.rhythm import RhythmFixes  # noqa: PLC0415

        from choirscan import ranges  # noqa: PLC0415

        label_checks = [x.as_json() for x in ranges.check(rec)]
        # One key signature per stretch between printed key changes (homr misreads it on some lines)
        from choirscan import keys  # noqa: PLC0415

        keys.steady(rec.xml)
        # One set of time signatures for all parts, the top number taken from the bars
        from choirscan import meter  # noqa: PLC0415

        unread_meters: set[int] = set()
        meter.unify(rec.xml, rec.spans, unread_meters)
        fixes = RhythmFixes()
        score, more, voices = build_mapped(rec.xml, rec.slot_lines, rec.spans, fixes)
        warnings += more
        # Again on the singers' parts: bars a voice has no staff in get the meter too
        meter.unify(score)
        # Notes the rhythm repair moved keep their place on the image; guessed bars get flagged
        fixes.apply_to(rec.anchors)
        if fixes.summary():
            warnings.append(fixes.summary())
        gray = None
        if words:
            import cv2  # noqa: PLC0415

            gray = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
        # The printed tempo marks: written into the score, and kept out of the lyrics
        from choirscan import tempo  # noqa: PLC0415

        marks = tempo.find(rec, words, *tempo.time_signature(score))
        tempo.write(score, marks)
        used = {w.index for mark in marks for w in mark.words}
        lyric_words = [w for i, w in enumerate(words) if i not in used]
        placed = attach_lyrics(score, rec, voices, lyric_words, gray)
        # Ties homr missed: a repeated note without its own syllable is held
        from choirscan.ties import tie_unsung  # noqa: PLC0415

        tie_unsung(score)
        # The score's own bar numbers: a pickup is bar 0, and printed numbers win
        from choirscan.numbering import number_bars  # noqa: PLC0415

        first_bar = number_bars(score, rec, words)
        if unread_meters:
            # No guessing: say where the meter couldn't be read (the old one is kept there)
            at = ", ".join(str(first_bar + g) for g in sorted(unread_meters))
            warnings.append(f"Time signature: couldn't read the one printed at bar {at}; check the beats there.")
        path = os.path.join(out_dir, "full.musicxml")
        _write(score, path)
        from choirscan import positions  # noqa: PLC0415

        picks: dict = {}
        placed_notes = positions.write(os.path.join(out_dir, "positions.json"), score, rec, voices, picks)
        # Other likely readings of the bars homr was unsure of, for the app's "Check bars" screen
        from choirscan import candidates  # noqa: PLC0415

        if gray is None:
            import cv2  # noqa: PLC0415

            gray = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
        unsure_bars = candidates.write(os.path.join(out_dir, "candidates.json"), score, picks, placed_notes, gray)
        return json.dumps(
            {
                "ok": True,
                "path": path,
                "measures": measure_count(score),
                "firstBar": first_bar,
                "voices": _summary(score),
                "lyricsPlaced": placed,
                "unsureBars": unsure_bars,
                "tempos": [{"bar": m.bar, "quarters": m.quarters, "text": " ".join(w.text for w in m.words)} for m in marks],
                "warnings": warnings,
                "labelChecks": label_checks,
            }
        )
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()})


def trim(full_path: str, start: int, count: int, out_path: str) -> str:
    """Keeps `count` bars from bar `start` (0-based) and writes the practice score."""
    from choirscan.voices import trim as do_trim  # noqa: PLC0415

    count = max(1, int(count))
    score = ET.parse(full_path).getroot()
    _write(do_trim(score, int(start), count), out_path)
    return json.dumps({"ok": True, "path": out_path, "measures": count, "voices": _summary(ET.parse(out_path).getroot())})


def stitch(paths_json: str, out_path: str) -> str:
    """Joins the pieces of a section that runs over several pages into one image.

    paths_json: ["piece1.png", "piece2.png", ...] in singing order.
    Writes out_path and returns {"ok", "width", "height",
    "pieces": [{"top", "left", "width", "height", "scale"}]} (see choirscan/stitch.py).
    """
    try:
        from choirscan.stitch import stitch_files  # noqa: PLC0415

        return json.dumps({"ok": True, **stitch_files(json.loads(paths_json), out_path)})
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()})
