"""Builds the public-domain closed-score set in tests/data/choral for tests/scoreboard.py.

Bach chorales from the music21 corpus (public domain), 10 bars each, written the way
hymnals print them: soprano and alto on one treble staff (stems up / stems down), tenor
and bass on one bass staff. Two voices sharing a staff is where reading goes wrong most,
so this set is the scoreboard's main public test of it. Per piece:

    gt.musicxml          the answer key (closed score, two voices per staff)
    clean.png            rendered by Verovio, 2100 px wide
    photo.jpg            the same page as a phone photo (perspective, uneven light, blur, noise, JPEG)
    *.words.json         OCR word boxes for each image (rapidocr, standing in for ML Kit)
    case.json            {"source", "layout", "gt_codes"}

  python tests/corpus/make_choral.py [out_dir]

Needs music21, verovio, cairosvg, opencv-python-headless and rapidocr.
"""
import copy, json, os, sys

import cairosvg
import cv2
import music21 as m
import numpy as np
import verovio

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "data", "choral")
COUNT = 8
BARS = 10
# Chorales already used by tests/data/gt and tests/data/corpus
USED = {"bwv10.7", "bwv140.7", "bwv144.6", "bwv108.6", "bwv66.6", "bwv244.10", "bwv57.8"}


def pick() -> list[str]:
    out = []
    for path in sorted(str(p) for p in m.corpus.getComposer("bach")):
        name = os.path.basename(path).rsplit(".", 1)[0]
        if not name.startswith("bwv") or name in USED or not path.endswith((".mxl", ".xml", ".musicxml")):
            continue
        s = m.corpus.parse(path)
        if len(s.parts) != 4 or len(s.parts[0].getElementsByClass("Measure")) < BARS + 1:
            continue
        if not any(n.lyrics for n in s.parts[0].recurse().notes):
            continue
        out.append(name)
        if len(out) == COUNT:
            break
    return out


def closed(ex: m.stream.Score) -> m.stream.Score:
    sc = m.stream.Score()
    for a, b, clef in [(0, 1, m.clef.TrebleClef()), (2, 3, m.clef.BassClef())]:
        part = m.stream.Part()
        ma_list = ex.parts[a].getElementsByClass("Measure")
        mb_list = ex.parts[b].getElementsByClass("Measure")
        for k, (ma, mb) in enumerate(zip(ma_list, mb_list)):
            nm = m.stream.Measure(number=ma.number)
            for el in ma.getElementsByClass((m.meter.TimeSignature, m.key.KeySignature)):
                nm.insert(el.offset, copy.deepcopy(el))
            if k == 0:
                nm.insert(0, copy.deepcopy(clef))
            for i, src in enumerate((ma, mb)):
                v = m.stream.Voice(id=str(i + 1))
                for n in src.notesAndRests:
                    n2 = copy.deepcopy(n)
                    n2.stemDirection = "up" if i == 0 else "down"
                    # Lyrics once per staff pair, under the soprano, as hymnals print them
                    n2.lyrics = n2.lyrics[:1] if (a == 0 and i == 0) else []
                    v.insert(n.offset, n2)
                nm.insert(0, v)
            part.append(nm)
        sc.insert(0, part)
    return sc


def render(xml: str, png: str) -> None:
    tk = verovio.toolkit()
    tk.setOptions({"pageWidth": 2100, "pageHeight": 6000, "adjustPageHeight": True, "scale": 40,
                   "footer": "none", "header": "none"})
    tk.loadFile(xml)
    assert tk.getPageCount() == 1, xml
    cairosvg.svg2png(bytestring=tk.renderToSVG(1).encode(), write_to=png, output_width=2100, background_color="white")


def photo(src: str, dst: str, rng: np.random.Generator) -> None:
    """A phone photo of the page: tilted, warm uneven light, soft focus, sensor noise, JPEG."""
    im = cv2.imread(src)
    pad = 120
    im = cv2.copyMakeBorder(im, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(235, 235, 230))
    H, W = im.shape[:2]
    j = lambda: rng.uniform(-0.04, 0.04)  # noqa: E731
    srcq = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
    dstq = np.float32([[W * j() + 40, H * j() + 30], [W + W * j() - 30, H * j() + 10],
                       [W + W * j() - 10, H + H * j() - 40], [W * j() + 20, H + H * j() - 20]])
    im = cv2.warpPerspective(im, cv2.getPerspectiveTransform(srcq, dstq), (W, H), borderValue=(60, 60, 60))
    yy, xx = np.mgrid[0:H, 0:W]
    g = 0.72 + 0.28 * np.exp(-(((xx - W * 0.35) / (W * 0.7)) ** 2 + ((yy - H * 0.3) / (H * 0.8)) ** 2))
    im = (im.astype(np.float32) * g[..., None] * np.array([0.92, 0.97, 1.0])).clip(0, 255)
    im = cv2.GaussianBlur(im, (0, 0), 1.3)
    im = (im + rng.normal(0, 7, im.shape)).clip(0, 255).astype(np.uint8)
    im = cv2.resize(im, (int(W * 0.75), int(H * 0.75)), interpolation=cv2.INTER_AREA)
    cv2.imwrite(dst, im, [cv2.IMWRITE_JPEG_QUALITY, 72])


def words(img: str) -> None:
    from rapidocr import RapidOCR  # noqa: PLC0415

    res = RapidOCR()(img, return_word_box=True)
    out = []
    for line in getattr(res, "word_results", None) or []:
        for text, _score, box in line:
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            out.append(dict(text=text, left=min(xs), top=min(ys), right=max(xs), bottom=max(ys)))
    json.dump(out, open(img.rsplit(".", 1)[0] + ".words.json", "w"))


def main() -> None:
    rng = np.random.default_rng(11)
    for name in pick():
        s = m.corpus.parse("bach/" + name)
        first = s.parts[0].getElementsByClass("Measure")[0].number
        ex = s.measures(first, first + BARS - 1)
        folder = os.path.join(OUT, name)
        os.makedirs(folder, exist_ok=True)
        gt = os.path.join(folder, "gt.musicxml")
        closed(ex).write("musicxml", gt)
        render(gt, os.path.join(folder, "clean.png"))
        photo(os.path.join(folder, "clean.png"), os.path.join(folder, "photo.jpg"), rng)
        for img in ("clean.png", "photo.jpg"):
            words(os.path.join(folder, img))
        json.dump({"source": f"music21 corpus: bach/{name}, bars {first}-{first + BARS - 1}",
                   "layout": [["S", "A"], ["T", "B"]], "gt_codes": [["S", "A"], ["T", "B"]]},
                  open(os.path.join(folder, "case.json"), "w"), indent=1)
        print(name, "done")


if __name__ == "__main__":
    main()
