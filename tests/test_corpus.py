"""Scorecard: how well staff labels are found on whole public-domain scores.

Each piece in tests/data/corpus (made by tests/corpus/make_corpus.py) is read like a
whole score in the app, with nothing chosen by the user. Per piece: lines of music
found against the expected count, and the share of staves whose part label is right.
A keyboard staff counts as right when it's skipped or read as that keyboard.
Fails when a piece drops below its floor in expected.json ("floor"); --update raises
the floors to today's results, so the scorecard can only go up.

  python tests/test_corpus.py [--models DIR] [--update] [corpus_dir]
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
sys.path.insert(0, HERE)

args = [a for a in sys.argv[1:] if not a.startswith("--")]
models = os.path.expanduser("~/.cache/choirscan-models")
if "--models" in sys.argv:
    models = os.path.expanduser(sys.argv[sys.argv.index("--models") + 1])
    args = [a for a in args if a != sys.argv[sys.argv.index("--models") + 1]]
root = args[0] if args else os.path.join(HERE, "data", "corpus")
update = "--update" in sys.argv

from PIL import Image  # noqa: E402
from fake_bridge import FakeBridge  # noqa: E402
from choirscan import app  # noqa: E402
from choirscan.staffmap import KEYBOARD_CODES  # noqa: E402

app.setup(models, FakeBridge())


def read(folder: str, pages: list[str]) -> dict:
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
    joined = os.path.join(folder, "_joined.png")
    out.save(joined)
    try:
        d = json.loads(app.detect(joined, json.dumps({"staves": [["S"], ["A"], ["T"], ["B"]], "pages": meta}), json.dumps(words)))
    finally:
        os.remove(joined)
    if d.get("error"):
        raise RuntimeError(d["error"])
    return d


def right(got: list[str], want: list[str]) -> bool:
    if not want:
        return not got or set(got) <= set(KEYBOARD_CODES)
    return got == want


failed = 0
total_ok = total = 0
for name in sorted(os.listdir(root)):
    folder = os.path.join(root, name)
    exp_path = os.path.join(folder, "expected.json")
    if not os.path.isfile(exp_path):
        continue
    exp = json.load(open(exp_path))
    got = read(folder, exp["pages"])["labels"]
    want = exp["labels"]
    n = sum(len(r) for r in want)
    ok = 0
    wrong = []
    if len(got) == len(want):
        for s, (g, w) in enumerate(zip(got, want)):
            if len(g) != len(w):
                wrong.append(f"line {s + 1}: {len(g)} staves, want {len(w)}")
                continue
            for k, (a, b) in enumerate(zip(g, w)):
                if right(a, b):
                    ok += 1
                elif len(wrong) < 4:
                    wrong.append(f"line {s + 1} staff {k + 1}: {' '.join(a) or '-'} (want {' '.join(b) or '-'})")
    score = ok / n if n else 0.0
    total_ok, total = total_ok + ok, total + n
    floor = exp.get("floor", 0.0)
    status = "OK  " if score >= floor - 1e-9 else "FAIL"
    if status == "FAIL":
        failed += 1
    print(f"{status} {name:28s} lines {len(got)}/{len(want)}  labels {score:4.0%}  (floor {floor:.0%})")
    for line in wrong[:4]:
        print("       " + line)
    if update and score > floor:
        exp["floor"] = round(score, 3)
        json.dump(exp, open(exp_path, "w"), indent=1)
print(f"TOTAL labels right: {total_ok}/{total} = {total_ok / max(total, 1):.0%}")
if failed:
    print(f"FAIL: {failed} piece(s) below their floor")
    sys.exit(1)
print("PASS: corpus scorecard")
