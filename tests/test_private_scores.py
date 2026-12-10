"""Staff labels on real scores that can't live in this repository (purchased or
copyrighted PDFs). Give it a folder with one subfolder per score:

    <score>/page-1.png, page-1.words.json, ...   pages and their word boxes (tests/make_words.py)
    or, as the app's "Send my staff fixes" zip unpacks: crop.png, words.json, page PNGs and an
    expected.json with "image", "words", "placements" (and the app's first "guess").

    <score>/expected.json                        {"pages": [...], "labels": [[[codes] per 5-line staff] per system],
                                                  "lefts": [x where each system starts] (optional, within 15 px),
                                                  "floor": share of staves that must be right (optional),
                                                  "system_pages": page of each system (optional; with a floor,
                                                  systems are matched page by page, so a page read as the
                                                  wrong number of systems only costs that page)}

Without "floor" every system must match. With it (scores the app doesn't get fully right
yet, whose "labels" are the hand-checked truth) the piece passes when at least that share
of staves is right; --floors raises floors to today's results.

  python tests/test_private_scores.py /path/to/scores [--write]

Skips (exit 0) when the folder isn't there. --write saves the current labels as expected.
"""
import json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
sys.path.insert(0, HERE)

args = [a for a in sys.argv[1:] if not a.startswith("--")]
root = args[0] if args else os.environ.get("CHOIRSCAN_PRIVATE_SCORES", "")
write = "--write" in sys.argv
floors = "--floors" in sys.argv
if not root or not os.path.isdir(root):
    print("SKIP: no private scores folder")
    sys.exit(0)

from PIL import Image  # noqa: E402
from fake_bridge import FakeBridge  # noqa: E402
from choirscan import app  # noqa: E402
from choirscan.staffmap import KEYBOARD_CODES as KEYBOARD  # noqa: E402

app.setup(os.path.expanduser("~/.cache/choirscan-models"), FakeBridge())


def detect_saved(folder: str, exp: dict) -> dict:
    """A case sent from the app ("Send my staff fixes"): its crop.png, words and page placements as the app had them."""
    image = os.path.join(folder, exp["image"])
    words = open(os.path.join(folder, exp.get("words", "words.json"))).read()
    meta = [dict(path=os.path.join(folder, p["file"]), left=p["left"], top=p["top"], scale=p["scale"])
            for p in exp.get("placements", [])]
    layout = {"staves": [["S"], ["A"], ["T"], ["B"]]}
    if meta:
        layout["pages"] = meta
    d = json.loads(app.detect(image, json.dumps(layout), words))
    if d.get("error"):
        raise RuntimeError(d["error"])
    return d


def detect_for(folder: str, pages: list[str]) -> dict:
    """Joins the pages like the app's whole-score mode and reads the staff map."""
    ims = [Image.open(os.path.join(folder, p)).convert("L") for p in pages]
    out = Image.new("L", (max(i.width for i in ims), sum(i.height for i in ims)), 255)
    words, meta, y = [], [], 0
    for p, im in zip(pages, ims):
        path = os.path.join(folder, p)
        out.paste(im, (0, y))
        meta.append({"path": path, "left": 0, "top": y, "scale": 1.0})
        wpath = path.rsplit(".", 1)[0] + ".words.json"
        for w in json.load(open(wpath)) if os.path.exists(wpath) else []:
            words.append(dict(w, top=w["top"] + y, bottom=w["bottom"] + y))
        y += im.height
    with tempfile.TemporaryDirectory() as tmp:
        joined = os.path.join(tmp, "joined.png")
        out.save(joined)
        layout = {"staves": [["S"], ["A"], ["T"], ["B"]], "pages": meta}
        d = json.loads(app.detect(joined, json.dumps(layout), json.dumps(words)))
    if d.get("error"):
        raise RuntimeError(d["error"])
    return d


def same_staff(got: list[str], want: list[str]) -> bool:
    """A staff read right; a keyboard or other instrument left unlabelled (or a staff to skip
    labelled as a keyboard hand) counts as right: none is sung."""
    if got == want:
        return True

    def unsung(x: list[str]) -> bool:  # skipped, a keyboard, or an instrument the user named
        return not x or set(x) <= KEYBOARD or not any(c.rstrip("123") in ("S", "A", "T", "B", "Br", "Solo") for c in x)

    return unsung(want) and (not got or set(got) <= KEYBOARD)


def page_of(folder: str, pages: list[str], systems: list) -> list[int]:
    """1-based page of each system, from its top edge in the joined image."""
    tops, y = [], 0
    for p in pages:
        tops.append(y)
        y += Image.open(os.path.join(folder, p)).height
    return [sum(1 for t in tops if t <= min(s["top"] for s in row)) for row in systems]


failed = 0
for name in sorted(os.listdir(root)):
    folder = os.path.join(root, name)
    exp_path = os.path.join(folder, "expected.json")
    if not os.path.isfile(exp_path):
        continue
    exp = json.load(open(exp_path))
    d = detect_saved(folder, exp) if "image" in exp else detect_for(folder, exp["pages"])
    got = d["labels"]
    lefts = [round(min(s["left"] for s in row)) for row in d["systems"]]
    pages = page_of(folder, exp["pages"], d["systems"]) if "pages" in exp else [1] * len(d["systems"])
    if write and "guess" in exp:
        print(f"KEPT {name}: its labels are the user's own fixes")
        continue
    if write:
        exp["labels"] = got
        if "system_pages" in exp:
            exp["system_pages"] = pages
        if "lefts" in exp:
            exp["lefts"] = lefts
        json.dump(exp, open(exp_path, "w"), indent=1)
        print(f"WROTE {name}: {len(got)} systems")
        continue
    want = exp["labels"]
    if "floor" in exp:
        ok = n = 0
        want_pages = exp.get("system_pages")
        if want_pages:
            pairs = []
            for pg in sorted(set(want_pages) | set(pages)):
                g_pg = [g for g, q in zip(got, pages) if q == pg]
                w_pg = [w for w, q in zip(want, want_pages) if q == pg]
                pairs += list(zip(g_pg, w_pg)) + [(None, w) for w in w_pg[len(g_pg):]]
        else:
            pairs = list(zip(got, want)) + [(None, w) for w in want[len(got):]]
        for g, w in pairs:
            n += len(w)
            if g is not None and len(g) == len(w):
                ok += sum(1 for a, b in zip(g, w) if same_staff(a, b))
        share = ok / n if n else 0.0
        if floors and share > exp["floor"]:
            exp["floor"] = int(share * 1000) / 1000
            json.dump(exp, open(exp_path, "w"), indent=1)
        if share + 1e-9 < exp["floor"]:
            failed += 1
            print(f"FAIL {name}: {share:.0%} of staves right (floor {exp['floor']:.0%})")
        else:
            print(f"PASS {name}: {share:.0%} of staves right (floor {exp['floor']:.0%}), {len(got)}/{len(want)} systems")
        continue
    if "lefts" in exp and len(exp["lefts"]) == len(lefts):
        late = [i for i, (a, b) in enumerate(zip(lefts, exp["lefts"])) if abs(a - b) > 15]
        if late:
            failed += 1
            print(f"FAIL {name}: systems {[i + 1 for i in late]} start at {[lefts[i] for i in late]}, want {[exp['lefts'][i] for i in late]}")
            continue
    bad = [i for i in range(max(len(got), len(want))) if i >= len(got) or i >= len(want) or got[i] != want[i]]
    if bad or len(got) != len(want):
        failed += 1
        print(f"FAIL {name}: {len(got)} systems (want {len(want)})")
        for i in bad[:8]:
            print(f"  system {i + 1}: got {got[i] if i < len(got) else '-'} want {want[i] if i < len(want) else '-'}")
    else:
        print(f"PASS {name}: {len(got)} systems")
sys.exit(1 if failed else 0)
