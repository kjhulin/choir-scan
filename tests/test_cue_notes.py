"""Small (cue) notes printed for one verse's rhythm, see choirscan/cue.py.

    cue-hymn.png  a one-staff hymn with three verses (our own words and tune, made with
                  make_cue_xml.py + render.js in data/cue_notes). Bar 3: a whole note for
                  verses 1 and 3, small quarter-quarter-half for verse 2 ("his ho-ly").
                  Bar 6: two half notes; verse 3 sings two small quarters for the first.

The small notes must stay out of the normal rhythm, come out as a <cue/> second voice of
their bar, and carry their verse's syllables.

    python tests/test_cue_notes.py --models ~/.cache/choirscan-models
"""
import argparse, json, os, sys, tempfile
import xml.etree.ElementTree as ET
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
sys.path.insert(0, HERE)
ap = argparse.ArgumentParser()
ap.add_argument("--models", default=os.path.expanduser("~/.cache/choirscan-models"))
args = ap.parse_args()

from fake_bridge import FakeBridge  # noqa: E402
from choirscan import app  # noqa: E402

app.setup(os.path.expanduser(args.models), FakeBridge())
DATA = os.path.join(HERE, "data", "cue_notes")
img = os.path.join(DATA, "cue-hymn.png")
words = open(os.path.join(DATA, "cue-hymn.words.json")).read()
d = json.loads(app.detect(img, json.dumps({"staves": [["S"]]}), words))
out = tempfile.mkdtemp()
r = json.loads(app.recognize(img, json.dumps({"systems": d["labels"]}), words, out))
assert r["ok"], r


def bar(n):
    m = ET.parse(r["path"]).getroot().find("part").findall("measure")[n - 1]
    normal, cue = [], []
    for el in m.findall("note"):
        if el.find("rest") is not None:
            continue
        lyr = {int(l.get("number")): l.findtext("text") for l in el.findall("lyric")}
        (cue if el.find("cue") is not None else normal).append((int(el.findtext("duration")), lyr))
    div = 1
    for part_m in ET.parse(r["path"]).getroot().find("part").findall("measure")[:n]:
        dv = part_m.findtext("attributes/divisions")
        div = int(dv) if dv else div
    return [(d / div, l) for d, l in normal], [(d / div, l) for d, l in cue]


failed = []


def check(what, got, want):
    ok = got == want
    print(("ok  " if ok else "FAIL"), what, got if not ok else "")
    if not ok:
        failed.append(what)


n3, c3 = bar(3)
check("bar 3 normal rhythm", [d for d, _ in n3], [4.0])
check("bar 3 small notes", [d for d, _ in c3], [1.0, 1.0, 2.0])
check("bar 3 verse 2 on the small notes", [l.get(2) for _, l in c3], ["his", "ho", "ly"])
check("bar 3 verses 1 and 3 on the whole note", sorted(n3[0][1]) if n3 else [], [1, 3])
n6, c6 = bar(6)
check("bar 6 normal rhythm", [d for d, _ in n6], [2.0, 2.0])
check("bar 6 small notes", [d for d, _ in c6], [1.0, 1.0])
check("bar 6 verse 3 on the small notes", [l.get(3) for _, l in c6], ["for", "the"])
for b in (1, 2, 4, 5, 8):
    check(f"bar {b} has no small notes", bar(b)[1], [])
if failed:
    print("FAILED:", ", ".join(failed))
    sys.exit(1)
print("ALL CUE NOTE TESTS PASSED")
