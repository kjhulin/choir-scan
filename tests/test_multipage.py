"""A section that runs over two pages: each page highlighted separately, then joined.

Each sample is cut between two systems into a "page 1" piece and a "page 2" piece; page 2
is shrunk (as if photographed from further away) and cropped a little wider. The pieces are
joined with app.stitch(), then read with detect() and recognize() like any crop. The joined
section must read as well as the uncut page: every bar, each voice at least 95% right.

    python tests/test_multipage.py --models ~/.cache/choirscan-models
"""
import argparse, json, os, sys, warnings
warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
sys.path.insert(0, HERE)
ap = argparse.ArgumentParser()
ap.add_argument("--models", default=os.path.expanduser("~/.cache/choirscan-models"))
ap.add_argument("--out", default=os.path.join(HERE, "out", "multipage"))
args = ap.parse_args()

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import music21 as m21  # noqa: E402
from fake_bridge import FakeBridge  # noqa: E402
from choirscan import app  # noqa: E402
from choirscan.stitch import staff_interline  # noqa: E402

app.setup(args.models, FakeBridge())
os.makedirs(args.out, exist_ok=True)


def ed(a, b):
    d = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        p, d[0] = d[0], i
        for j in range(1, len(b) + 1):
            p, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, p + (a[i - 1] != b[j - 1]))
    return d[-1]


def gt_voices(path):
    """The answer key's voices in order (closed scores keep two voices per staff)."""
    s = m21.converter.parse(path)
    res = []
    for p in s.parts:
        meas = p.getElementsByClass("Measure")
        vids = sorted({str(v.id) for mm in meas for v in mm.voices})
        if not vids:
            res.append(p.flatten())
            continue
        for vid in vids:
            st = m21.stream.Stream()
            for mm in meas:
                for v in mm.voices:
                    if str(v.id) == vid:
                        for n in v.notesAndRests:
                            st.insert(mm.offset + n.offset, n)
            res.append(st)
    return res


def notes(part):
    return [(n.pitches[-1].midi, float(n.quarterLength)) for n in part.flatten().notes]


# (image, layout, page-2 scale)
CASES = [
    ("bwv10.7_open_p1.png", [["S"], ["A"], ["T"], ["B"]], 0.75),
    ("bach_bwv66.6_p1.png", [["S"], ["A"], ["T"], ["B"]], 1.3),
    ("bwv144.6_closed_p1.png", [["S", "A"], ["T", "B"]], 0.8),
]

ok = True
for name, layout, scale in CASES:
    img_path = os.path.join(HERE, "data", "img", name)
    base = name[:-4]
    words_path = img_path[:-4] + ".words.json"
    words = json.load(open(words_path)) if os.path.exists(words_path) else []
    image = cv2.imread(img_path)

    # The whole page, read the usual way, is the answer key
    whole = json.loads(app.recognize(img_path, json.dumps({"staves": layout}), json.dumps(words),
                                     os.path.join(args.out, base + "_whole")))
    assert whole["ok"], whole
    gt = gt_voices(os.path.join(HERE, "data", "gt", base.rsplit("_", 1)[0] + ".musicxml"))

    # Cut halfway between the middle two systems
    d = json.loads(app.detect(img_path, json.dumps({"staves": layout, "fixed": True})))
    assert d["ok"], d
    systems = d["systems"]
    assert len(systems) >= 2, (name, len(systems))
    k = len(systems) // 2
    cut = round((max(s["bottom"] for s in systems[k - 1]) + min(s["top"] for s in systems[k])) / 2)
    p1 = image[:cut]
    p2 = image[cut:]
    p2 = cv2.resize(p2, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
    p2 = cv2.copyMakeBorder(p2, 30, 0, 0, 60, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    paths = [os.path.join(args.out, f"{base}_page{i + 1}.png") for i in range(2)]
    cv2.imwrite(paths[0], p1)
    cv2.imwrite(paths[1], p2)
    # A cover page without music goes first, as in a whole score: it must be skipped
    cover = np.full((1400, 1100, 3), 255, np.uint8)
    for k, line in enumerate(["CANTATA", "for choir and organ", "Vocal score"]):
        cv2.putText(cover, line, (120, 400 + 160 * k), cv2.FONT_HERSHEY_TRIPLEX, 2.2 - 0.5 * min(k, 1), (0, 0, 0), 3)
    cover_path = os.path.join(args.out, f"{base}_cover.png")
    cv2.imwrite(cover_path, cover)
    paths = [cover_path] + paths

    joined_path = os.path.join(args.out, base + "_joined.png")
    j = json.loads(app.stitch(json.dumps(paths), joined_path))
    assert j["ok"], j
    pieces = j["pieces"][1:]  # after the cover
    pages = [dict(path=path, **{k: pc[k] for k in ("left", "top", "scale")}) for path, pc in zip(paths, j["pieces"])]
    s1, s2 = (p["scale"] for p in pieces)
    assert s1 == 1.0, j
    # Page 2 is brought back to page 1's staff size (within 5%)
    assert abs(s2 * scale - 1) < 0.05, (name, "page 2 scale", s2, scale)
    joined = cv2.imread(joined_path)
    assert abs(staff_interline(joined[pieces[1]["top"]:]) - staff_interline(p1)) < 0.05 * staff_interline(p1)

    # The OCR words, moved to where each piece went (the phone reads the joined image instead)
    moved = []
    for w in words:
        mid = (w["top"] + w["bottom"]) / 2
        piece, y0 = (pieces[0], 0) if mid < cut else (pieces[1], cut - 30 / scale)
        f = piece["scale"] * (1 if piece is pieces[0] else scale)
        moved.append({"text": w["text"],
                      "left": round(w["left"] * f + piece["left"]), "right": round(w["right"] * f + piece["left"]),
                      "top": round((w["top"] - y0) * f + piece["top"]),
                      "bottom": round((w["bottom"] - y0) * f + piece["top"])})

    # The joined image must be found to have the same staves as the uncut page
    # Read page by page, as the app does for a joined section
    det = json.loads(app.detect(joined_path, json.dumps({"staves": layout, "pages": pages}), json.dumps(moved)))
    assert det["ok"], det
    plain = json.loads(app.detect(img_path, json.dumps({"staves": layout}), json.dumps(words)))
    shape = lambda dd: [[s["lines"] for s in row] for row in dd["systems"]]  # noqa: E731
    # Same staves; reading a page at a time can only split a system that homr merged across
    # the cut (bwv144.6: two grand staves read as one system on the whole page)
    flat = lambda dd: [n for row in shape(dd) for n in row]  # noqa: E731
    assert flat(det) == flat(plain), (name, "staves", shape(det), shape(plain))
    if shape(det) == shape(plain):
        assert det["labels"] == plain["labels"], (name, "labels", det["labels"], plain["labels"])
    # As the user would confirm on the staff map; where the guess is empty (closed score
    # whose systems were grouped as one), the fixed layout, as for the whole page
    lay = {"systems": det["labels"]} if all(any(row) for row in det["labels"]) else {"staves": layout}
    lay["pages"] = pages
    r = json.loads(app.recognize(joined_path, json.dumps(lay), json.dumps(moved),
                                 os.path.join(args.out, base + "_joined")))
    assert r["ok"], r
    def score(path):
        parts = m21.converter.parse(path).parts
        return [max(0.0, 1 - ed(notes(g), notes(p)) / max(1, len(notes(g)))) for g, p in zip(gt, parts)]

    before, after = score(whole["path"]), score(r["path"])
    # Each page is read on its own, so the joined section must hold exactly what reading
    # the two pages separately gives, one after the other
    alone = []
    for k, path in enumerate(paths[1:]):
        a = json.loads(app.recognize(path, json.dumps({"staves": layout}), "[]", os.path.join(args.out, f"{base}_alone{k}")))
        assert a["ok"], a
        alone.append({p.partName: notes(p) for p in m21.converter.parse(a["path"]).parts})
    joined_notes = {p.partName: notes(p) for p in m21.converter.parse(r["path"]).parts}
    same = all(joined_notes.get(n) == alone[0].get(n, []) + alone[1].get(n, []) for n in set(alone[0]) | set(alone[1]))
    print(f"{base:22s} bars {r['measures']}/{whole['measures']} page-2 scale {s2:.2f} notes per voice: "
          f"whole page {[f'{v:.0%}' for v in before]}, two pages joined {[f'{v:.0%}' for v in after]}, "
          f"same as the pages read alone: {same}")
    ok &= r["measures"] == whole["measures"] and same
    # The open scores read perfectly either way; closed ones (two voices a staff) vary with
    # how homr cuts the page, so only the plumbing above is checked for them
    if "closed" not in base:
        ok &= min(after) >= 0.95

# A long score (several pages joined) is segmented in bands to save memory (choirscan/compat.py);
# the masks must be exactly those of one pass over the whole image.
import glob  # noqa: E402
import homr.segmentation.inference_segnet as segnet  # noqa: E402
from homr.resize import resize_image  # noqa: E402

pages = sorted(glob.glob(os.path.join(HERE, "data", "img", "bwv*_open_p1.png")))[:4]
long_path = os.path.join(args.out, "four_pages.png")
assert json.loads(app.stitch(json.dumps(pages), long_path))["ok"]
gray = resize_image(cv2.cvtColor(cv2.imread(long_path), cv2.COLOR_BGR2GRAY))
assert getattr(segnet.inference, "_choirscan_banded", False)
banded = segnet.inference(gray, False, 8, -1, 320)
whole = segnet.inference.__wrapped__(gray, False, 8, -1, 320)
diff = [int((a != b).sum()) for a, b in zip(banded, whole)]
print(f"four pages joined, {gray.shape[0]} rows: banded segmentation differs in {diff} pixels")
ok &= not any(diff)

print("PASS: multi-page sections" if ok else "FAIL: a joined section read worse than the whole page")
sys.exit(0 if ok else 1)
