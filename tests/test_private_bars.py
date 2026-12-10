"""Bar lengths on real scores that can't live in this repository (see test_private_scores.py
for the folder layout). For each score whose expected.json has "bars_off" (0-based bars of
full.musicxml allowed to differ from the time signature: pickups, known misreads), the whole
section is read and every other bar must add up in every part.

  python tests/test_private_bars.py /mnt/project-files/omr-eval/real/labels [--models DIR]

Cold Winter's Night (phone section): the piano right hand has two voices, stems up and stems
down, each counting its own beats; homr's shared timeline used to make bars 53, 56, 67 and 82
too long. Skips (exit 0) when the folder isn't there.
"""
import json, os, sys, tempfile
import xml.etree.ElementTree as ET
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
sys.path.insert(0, HERE)

args = [a for a in sys.argv[1:] if not a.startswith("--")]
root = args[0] if args else os.environ.get("CHOIRSCAN_PRIVATE_SCORES", "")
models = sys.argv[sys.argv.index("--models") + 1] if "--models" in sys.argv else "~/.cache/choirscan-models"
if not root or not os.path.isdir(root):
    print("SKIP: no private scores folder")
    sys.exit(0)

from fake_bridge import FakeBridge  # noqa: E402
from choirscan import app  # noqa: E402

app.setup(os.path.expanduser(models), FakeBridge())


def bar_lengths(path):
    """{part name: [length of each bar in quarters]} and the time signature's bar length per bar."""
    sc = ET.parse(path).getroot()
    names = {p.get("id"): p.findtext("part-name") for p in sc.iter("score-part")}
    out, nominal = {}, []
    for k, part in enumerate(sc.findall("part")):
        lens, div, bar = [], 1, Fraction(4)
        for m in part.findall("measure"):
            for a in m.findall("attributes"):
                div = int(a.findtext("divisions") or div)
                if a.find("time") is not None:
                    bar = Fraction(4 * int(a.findtext("time/beats")), int(a.findtext("time/beat-type")))
            t = best = 0
            for el in m:
                if el.tag == "backup":
                    t -= int(el.findtext("duration"))
                elif el.tag == "forward":
                    t += int(el.findtext("duration"))
                elif el.tag == "note" and el.find("chord") is None:
                    t += int(el.findtext("duration") or 0)
                    best = max(best, t)
            lens.append(Fraction(best, div))
            if k == 0:
                nominal.append(bar)
        out[names[part.get("id")]] = lens
    return out, nominal


ok, ran = True, 0
for name in sorted(os.listdir(root)):
    folder = os.path.join(root, name)
    exp_path = os.path.join(folder, "expected.json")
    if not os.path.exists(exp_path):
        continue
    exp = json.load(open(exp_path))
    if "bars_off" not in exp:
        continue
    ran += 1
    image = os.path.join(folder, exp.get("image", "crop.png"))
    words = open(os.path.join(folder, exp.get("words", "words.json"))).read()
    with tempfile.TemporaryDirectory() as out:
        r = json.loads(app.recognize(image, json.dumps({"systems": exp["labels"]}), words, out))
        assert r.get("ok"), r
        lens, nominal = bar_lengths(r["path"])
    allowed = set(exp["bars_off"])
    off = sorted({i for ls in lens.values() for i, x in enumerate(ls) if x != nominal[i]} - allowed)
    print(f"{name}: {len(nominal)} bars, off: {[(i, {p: float(ls[i]) for p, ls in lens.items()}) for i in off][:5]}")
    if off:
        ok = False
if not ran:
    print("SKIP: no score with bars_off")
print("PASS: private bar lengths" if ok else "FAIL: bars that don't add up")
sys.exit(0 if ok else 1)
