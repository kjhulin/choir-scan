"""Piano and organ parts, read through detect() and the staff map.

    melody_piano.png  a melody staff over a piano grand staff
    organ.png         organ manuals (grand staff) and a pedal staff

Both are bars 1-8 of Bach's BWV 66.6 (made with data/keyboard/make_keyboard.py). With a
keyboard layout remembered, the guess must label the hands (and pedals), and every hand
must come out as one part with its chords and inner voices.

    python tests/test_keyboard.py --models ~/.cache/choirscan-models
"""
import argparse, json, os, sys, warnings
from collections import Counter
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
DATA = os.path.join(HERE, "data", "keyboard")

chorale = m21.corpus.parse("bach/bwv66.6").measures(1, 8)


def events(*parts):
    """(bar, onset in the bar in quarters, midi) of every note, ties joined. Counted per bar,
    so one misread rhythm costs only its own bar instead of shifting everything after it."""
    out = Counter()
    for p in parts:
        for i, bar in enumerate(p.stripTies().getElementsByClass("Measure")):
            for n in bar.flatten().notes:
                for pitch in n.pitches:
                    out[(i, round(float(n.offset), 3), pitch.midi)] += 1
    return out


S, A, T, B = chorale.parts
CASES = [
    ("melody_piano.png", [["S"], ["PnoR"], ["PnoL"]], [[1, 2]],
     {"Soprano": events(S), "Piano right hand": events(S, A), "Piano left hand": events(T, B)}),
    ("organ.png", [["OrgR"], ["OrgL"], ["Ped"]], [[2, 1]],
     {"Organ right hand": events(S, A), "Organ left hand": events(T), "Organ pedals": events(B)}),
]
ok = True
for name, layout, shape, expect in CASES:
    img = os.path.join(DATA, name)
    d = json.loads(app.detect(img, json.dumps({"staves": layout})))
    assert d["ok"], d
    got_shape = [[s["lines"] for s in row] for row in d["systems"]]
    assert got_shape == shape, (name, got_shape)
    assert d["labels"] == [layout], (name, d["labels"])
    out = os.path.join(args.out, name[:-4])
    r = json.loads(app.recognize(img, json.dumps({"systems": d["labels"]}), "[]", out))
    assert r["ok"], r
    assert r["measures"] == 8, r["measures"]
    parts = m21.converter.parse(r["path"]).parts
    assert sorted(p.partName for p in parts) == sorted(expect), [p.partName for p in parts]
    scores = {}
    for p in parts:
        got, want = events(p), expect[p.partName]
        hit = sum((got & want).values())
        prec, rec = hit / max(sum(got.values()), 1), hit / max(sum(want.values()), 1)
        scores[p.partName] = 2 * prec * rec / max(prec + rec, 1e-9)
    print(name, {k: f"{v:.0%}" for k, v in scores.items()})
    # Every hand has notes placed on the scan for the moving highlight
    pos = json.load(open(os.path.join(out, "positions.json")))
    import xml.etree.ElementTree as ET  # noqa: PLC0415
    ids = {sp.findtext("part-name"): sp.get("id") for sp in ET.parse(r["path"]).getroot().iter("score-part")}
    placed = {n: len(pos["notes"].get(i, [])) for n, i in ids.items()}
    print("  placed on the scan:", placed)
    # With OpenCV 4.5 (as on the phone and in CI) homr reads one pair of eighths in the
    # melody of bar 3 as quarters (melody 87%, hands 97%); newer OpenCV reads all 100%.
    ok &= min(scores.values()) >= 0.85 and min(placed.values()) > 0
print("PASS: keyboard parts" if ok else "FAIL: a part is below 85% or has no positions")
sys.exit(0 if ok else 1)
