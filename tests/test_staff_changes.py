"""Scores whose staves change between systems, read through detect() and the staff map.

    solo_in_system2.png       SATB, then a Solo staff joins above the choir in system 2
    tb_shared_then_split.png  tenors and basses share a bass-clef staff in system 1, then
                              get their own staves in system 2 (tenor in tenor clef)

Both are bars 1-8 of Bach's BWV 66.6 (made with make_solo.py / make_tb.py in
data/staff_changes). The guess must label them right with an SATB layout remembered.

    python tests/test_staff_changes.py --models ~/.cache/choirscan-models
"""
import argparse, json, os, sys, warnings
warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
sys.path.insert(0, HERE)
ap = argparse.ArgumentParser()
ap.add_argument("--models", default=os.path.expanduser("~/.cache/choirscan-models"))
ap.add_argument("--out", default=os.path.join(HERE, "out"))
args = ap.parse_args()

from fake_bridge import FakeBridge  # noqa: E402
from choirscan import app  # noqa: E402
import music21 as m21  # noqa: E402

app.setup(args.models, FakeBridge())
DATA = os.path.join(HERE, "data", "staff_changes")
SATB = [["S"], ["A"], ["T"], ["B"]]

chorale = m21.corpus.parse("bach/bwv66.6").measures(1, 8)
gt = {p.partName: [(n.pitch.midi, float(n.quarterLength)) for n in p.flatten().notes] for p in chorale.parts}
first_half = len(chorale.parts[0].measures(1, 4).flatten().notes)
gt_solo = [(p - 5, q) for p, q in gt["Soprano"][first_half:]]


def ed(a, b):
    d = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        p, d[0] = d[0], i
        for j in range(1, len(b) + 1):
            p, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, p + (a[i - 1] != b[j - 1]))
    return d[-1]


CASES = [
    ("solo_in_system2.png", [[1, 1, 1, 1], [1, 1, 1, 1, 1]],
     [SATB, [["Solo"]] + SATB], dict(gt, Solo=gt_solo)),
    ("tb_shared_then_split.png", [[1, 1, 1], [1, 1, 1, 1]],
     [[["S"], ["A"], ["T", "B"]], SATB], gt),
]
ok = True
for name, shape, labels, expect in CASES:
    img = os.path.join(DATA, name)
    d = json.loads(app.detect(img, json.dumps({"staves": SATB})))
    assert d["ok"], d
    got_shape = [[s["lines"] for s in row] for row in d["systems"]]
    assert got_shape == shape, (name, got_shape)
    assert d["labels"] == labels, (name, d["labels"])
    # The printed part names alone give the same labels, whatever layout was used last
    words = open(img[:-4] + ".words.json").read()
    named = json.loads(app.detect(img, json.dumps({"staves": [["S", "A"], ["T", "B"]]}), words))
    assert named["labels"] == labels, (name, "from names", named["labels"])
    r = json.loads(app.recognize(img, json.dumps({"systems": d["labels"]}), "[]", os.path.join(args.out, name[:-4])))
    assert r["ok"], r
    assert r["measures"] == 8, r["measures"]
    parts = m21.converter.parse(r["path"]).parts
    assert sorted(p.partName for p in parts) == sorted(expect), [p.partName for p in parts]
    scores = {}
    for p in parts:
        seq = [(n.pitches[-1].midi, float(n.quarterLength)) for n in p.flatten().notes]
        g = expect[p.partName]
        scores[p.partName] = max(0.0, 1 - ed(g, seq) / len(g))
    print(name, {k: f"{v:.0%}" for k, v in scores.items()})
    ok &= min(scores.values()) >= 0.95
print("PASS: staff changes" if ok else "FAIL: a voice is below 95%")
sys.exit(0 if ok else 1)
