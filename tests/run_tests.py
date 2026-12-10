"""Runs the phone's recognition pipeline on the sample excerpts and checks the results.

Uses the real onnxruntime wheel behind tests/fake_bridge.py, so the same Python code
path as on the phone (choirscan/ort_bridge.py) is exercised. Lyrics come from
precomputed OCR word boxes (data/img/*.words.json, made with make_words.py) standing in
for ML Kit.

    pip install numpy==1.26.2 opencv-python-headless==4.5.5.64 pillow typing_extensions onnxruntime music21
    python tests/run_tests.py --models ~/.cache/choirscan-models
"""
import argparse, glob, hashlib, json, os, sys, time, urllib.request, warnings, zipfile, io
warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
sys.path.insert(0, HERE)

ap = argparse.ArgumentParser()
ap.add_argument("--models", default=os.path.expanduser("~/.cache/choirscan-models"))
ap.add_argument("--out", default=os.path.join(HERE, "out"))
ap.add_argument("--only", default="")
args = ap.parse_args()

import onnxruntime  # noqa: E402,F401  the real one, used by FakeBridge
from fake_bridge import FakeBridge  # noqa: E402
from choirscan import app  # noqa: E402

os.makedirs(args.models, exist_ok=True)
for m in json.loads(app.required_models_json()):
    if not os.path.exists(os.path.join(args.models, m["file"])):
        for url in m["urls"]:  # our mirror first, then homr's own release
            print("downloading", url)
            try:
                data = urllib.request.urlopen(url).read()
            except OSError as e:
                print("  failed:", e)
                continue
            if m["sha256"] and hashlib.sha256(data).hexdigest() != m["sha256"]:
                print("  wrong checksum")
                continue
            zipfile.ZipFile(io.BytesIO(data)).extractall(args.models)
            break
        else:
            sys.exit(f"could not download {m['file']}")
bridge = FakeBridge()
app.setup(args.models, bridge)

import music21 as m21  # noqa: E402

def ed(a, b):
    d = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        p, d[0] = d[0], i
        for j in range(1, len(b) + 1):
            p, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, p + (a[i - 1] != b[j - 1]))
    return d[-1]

def gt_voices(path):
    s = m21.converter.parse(path); res = []
    for p in s.parts:
        meas = p.getElementsByClass("Measure")
        vids = sorted({str(v.id) for mm in meas for v in mm.voices})
        if not vids:
            res.append(p.flatten()); continue
        for vid in vids:
            st = m21.stream.Stream()
            for mm in meas:
                for v in mm.voices:
                    if str(v.id) == vid:
                        for n in v.notesAndRests: st.insert(mm.offset + n.offset, n)
            res.append(st)
    return res

def seq(stream):
    return [(n.pitches[-1].midi if n.isChord else n.pitch.midi, float(n.quarterLength), [(l.text, l.syllabic) for l in n.lyrics])
            for n in stream.flatten().notes]

LAYOUTS = {"open": [["S"], ["A"], ["T"], ["B"]], "closed": [["S", "A"], ["T", "B"]]}
rows = []
for gx in sorted(glob.glob(os.path.join(HERE, "data", "gt", "*.musicxml"))):
    base = os.path.basename(gx)[:-9]
    if args.only and args.only not in base: continue
    lay = "closed" if "closed" in base else "open"
    gv = gt_voices(gx)
    for img in sorted(glob.glob(os.path.join(HERE, "data", "img", base + "_*.*"))):
        if not img.endswith((".png", ".jpg")): continue
        kind = "photo" if "_photo" in img else "clean"
        wj = img.rsplit(".", 1)[0] + ".words.json"
        words = open(wj).read() if os.path.exists(wj) else "[]"
        t = time.time()
        r = json.loads(app.recognize(img, json.dumps({"staves": LAYOUTS[lay]}), words, os.path.join(args.out, f"{base}_{kind}")))
        if not r["ok"]:
            print(f"{base:16s} {kind:5s} ERROR {r['error']}"); rows.append((lay, kind, 0.0, None, None)); continue
        pv = m21.converter.parse(r["path"]).parts
        # A voice that split into sub-parts (Tenor 1, Tenor 2) is scored by its first sub-part,
        # the top line, which matches the top note the answer key's single line has.
        if len(pv) > len(gv):
            keep = [i for i, v in enumerate(r["voices"]) if not (len(v["code"]) > 1 and v["code"][-1] in "23" and v["code"][0] in "SATB")]
            pv = [pv[i] for i in keep]
        notes, lyr, hyph = [], [], []
        for i, g in enumerate(gv):
            gs = seq(g); ps = seq(pv[i]) if i < len(pv) else []
            notes.append(max(0, 1 - ed([x[:2] for x in gs], [x[:2] for x in ps]) / max(len(gs), 1)))
            gl = [x[2][0] for x in gs if x[2]]; pl = [x[2][0] for x in ps if x[2]]
            if gl:
                lyr.append(max(0, 1 - ed([t for t, _ in gl], [t for t, _ in pl]) / len(gl)))
                # same, but a syllable only counts if its hyphenation (begin/middle/end/single) is right too
                hyph.append(max(0, 1 - ed(gl, pl) / len(gl)))
        trimmed = json.loads(app.trim(r["path"], 0, 8, os.path.join(args.out, f"{base}_{kind}", "practice.musicxml")))
        assert trimmed["ok"] and len(m21.converter.parse(trimmed["path"]).parts[0].getElementsByClass("Measure")) <= 8
        import xml.etree.ElementTree as ET
        for part in ET.parse(trimmed["path"]).getroot().findall("part"):
            first = part.find("measure/attributes")
            for tag in ("divisions", "key", "time", "clef"):
                assert first is not None and first.find(tag) is not None, f"{base} {kind}: practice score lacks <{tag}>"
        # Every placed note carries the reader's certainty, which flags bars to check in the app
        pos = json.load(open(os.path.join(os.path.dirname(r["path"]), "positions.json")))
        confs = [n["conf"] for ns in pos["notes"].values() for n in ns]
        assert confs and all(0.0 <= c <= 1.0 for c in confs), f"{base} {kind}: positions.json lacks note certainty"
        if kind == "clean":
            # homr's own doubt (candidates.UNSURE); 0.5 marks bars the rhythm repair kept but asks
            # about (Kevin's rule: separate staves agreeing on an odd length, e.g. bwv108.6's
            # 3- and 2-beat phrase-end bars, are kept and flagged), which isn't the reader's doubt
            unsure = sum(c < 0.8 and c != 0.5 for c in confs)
            assert unsure <= max(2, len(confs) // 20), f"{base} {kind}: {unsure} of {len(confs)} notes flagged unsure"
        avg = sum(notes) / len(notes); ly = sum(lyr) / len(lyr) if lyr else None
        hy = sum(hyph) / len(hyph) if hyph else None
        print(f"{base:16s} {kind:5s} bars={r['measures']:2d} notes+rhythm per voice={[f'{x:.0%}' for x in notes]} "
              f"lyrics={'-' if ly is None else f'{ly:.0%}'} with-hyphens={'-' if hy is None else f'{hy:.0%}'} {time.time() - t:.0f}s {' '.join(r['warnings'])}")
        rows.append((lay, kind, avg, ly, hy))

print()
ok = True
for lay in ("open", "closed"):
    for kind in ("clean", "photo"):
        sel = [r for r in rows if r[0] == lay and r[1] == kind]
        if not sel: continue
        n = sum(r[2] for r in sel) / len(sel); ls = [r[3] for r in sel if r[3] is not None]
        hs = [r[4] for r in sel if r[4] is not None]
        print(f"{lay:6s} {kind:5s} notes+rhythm={n:.0%} lyrics={sum(ls) / len(ls):.0%} with-hyphens={sum(hs) / len(hs):.0%} (n={len(sel)})"
              if ls else f"{lay} {kind} notes+rhythm={n:.0%}")
        if kind == "clean" and n < 0.95:
            ok = False
print("PASS" if ok else "FAIL: clean scores below 95%")
sys.exit(0 if ok else 1)
