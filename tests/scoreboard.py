"""Scoreboard: how many bars the app reads exactly right, voice by voice, and whether the
app warns about the ones it gets wrong.

A bar of a voice is RIGHT when its notes (pitch, start in the bar, length) all match the
answer key; rests are not compared, they only shift where notes start. A bar is FLAGGED when
the app would mark it for checking, as ScoreEditor.issues() does on the phone: a note homr
was unsure of (conf < 0.8 in positions.json), a voice with more beats than the time
signature, or fewer beats than the other voices. The number that matters most is
"wrong, unflagged": a wrong note the singer would learn without any warning.

Cases:
  public  tests/data/gt + tests/data/img   Bach chorale excerpts, open and closed score, clean and photo
          tests/data/choral                hymnal-style closed score (tests/corpus/make_choral.py)
  private a folder of scores that can't live in this repository (--private DIR), each with
          expected.json as in test_private_scores.py; with a "gt" file (an answer key, e.g. a
          MusicXML export of a purchased score) its bars are scored like the public ones,
          otherwise only "bars that add up" and flags are counted.

Also lyrics: syllables of the first verse matched in order against the answer key. A private
case can carry its own lyric key in expected.json, "lyrics": {voice code: {verse: "Sing of Ma- ry,
..."}} (syllables split by spaces, a trailing "-" ignored), checked by eye; letters and apostrophes
are compared, case and punctuation aren't. "bar_count": N fails the run when the section
isn't read as N bars (a misread multi-measure rest count throws off every later bar).

  python tests/scoreboard.py [--models DIR] [--private DIR] [--only NAME] [--json OUT] [--update]

Fails when a public case reads fewer bars right, or more wrong bars unflagged, than in
tests/scoreboard_floor.json; --update writes today's public results there (only ever up).
"""
import argparse, glob, json, os, sys, tempfile, time
from collections import defaultdict
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
sys.path.insert(0, HERE)

ap = argparse.ArgumentParser()
ap.add_argument("--models", default="~/.cache/choirscan-models")
ap.add_argument("--private", default=os.environ.get("CHOIRSCAN_PRIVATE_SCORES", ""))
ap.add_argument("--only", default="")
ap.add_argument("--json", default="")
ap.add_argument("--update", action="store_true")
ap.add_argument("--no-public", action="store_true")
ap.add_argument("--keep", default="", help="copy each case's full.musicxml here (to look at lyrics and bars)")
ap.add_argument("--show", action="store_true", help="print the answer key and the reading of each wrong bar")
args = ap.parse_args()

import xml.etree.ElementTree as ET  # noqa: E402

import music21 as m21  # noqa: E402
from fake_bridge import FakeBridge  # noqa: E402
from PIL import Image  # noqa: E402

from choirscan import app  # noqa: E402

app.setup(os.path.expanduser(args.models), FakeBridge())
FLOOR = os.path.join(HERE, "scoreboard_floor.json")
UNSURE = 0.8  # ScoreEditor.UNSURE
EPS = Fraction(1, 96)

# ------------------------------------------------------------------ cases


def public_cases() -> list[dict]:
    out = []
    data = os.path.join(HERE, "data")
    for gx in sorted(glob.glob(os.path.join(data, "gt", "*.musicxml"))):
        base = os.path.basename(gx)[: -len(".musicxml")]
        closed = "closed" in base
        lay = [["S", "A"], ["T", "B"]] if closed else [["S"], ["A"], ["T"], ["B"]]
        for img in sorted(glob.glob(os.path.join(data, "img", base + "_*"))):
            if img.endswith((".png", ".jpg")):
                kind = "photo" if "_photo" in img else "clean"
                out.append(dict(name=f"{base}/{kind}", set="public", image=img, layout={"staves": lay},
                                words=_words(img), gt=gx, gt_codes=lay))
    for case in sorted(glob.glob(os.path.join(data, "choral", "*", "case.json"))):
        folder = os.path.dirname(case)
        c = json.load(open(case))
        for img in ("clean.png", "photo.jpg"):
            path = os.path.join(folder, img)
            out.append(dict(name=f"choral/{os.path.basename(folder)}/{img.split('.')[0]}", set="public", image=path,
                            layout={"staves": c["layout"]}, words=_words(path),
                            gt=os.path.join(folder, "gt.musicxml"), gt_codes=c["gt_codes"]))
    return out


def private_cases(root: str) -> list[dict]:
    out = []
    for name in sorted(os.listdir(root)):
        folder = os.path.join(root, name)
        exp_path = os.path.join(folder, "expected.json")
        if not os.path.isfile(exp_path):
            continue
        exp = json.load(open(exp_path))
        gt = os.path.join(folder, exp["gt"]) if exp.get("gt") else None
        case = dict(name=name, set="private", gt=gt, gt_codes=exp.get("gt_codes"), layout={"systems": exp["labels"]},
                    bars_off=exp.get("bars_off", []), meters=exp.get("meters", {}), lyrics=exp.get("lyrics", {}),
                    bar_count=exp.get("bar_count"))
        if "image" in exp:
            case.update(image=os.path.join(folder, exp["image"]),
                        words=open(os.path.join(folder, exp.get("words", "words.json"))).read())
            meta = [dict(path=os.path.join(folder, p["file"]), left=p["left"], top=p["top"], scale=p["scale"])
                    for p in exp.get("placements", [])]
            if meta:
                case["layout"]["pages"] = meta
        else:
            case.update(pages=[os.path.join(folder, p) for p in exp["pages"]])
        out.append(case)
    return out


def _words(img: str) -> str:
    w = img.rsplit(".", 1)[0] + ".words.json"
    return open(w).read() if os.path.exists(w) else "[]"


def _join(case: dict, tmp: str) -> None:
    """Pages read as one section, as the app does for a multi-page pick."""
    ims = [Image.open(p).convert("L") for p in case["pages"]]
    out = Image.new("L", (max(i.width for i in ims), sum(i.height for i in ims)), 255)
    words, meta, y = [], [], 0
    for p, im in zip(case["pages"], ims):
        out.paste(im, (0, y))
        meta.append({"path": p, "left": 0, "top": y, "scale": 1.0})
        for w in json.loads(_words(p)):
            words.append(dict(w, top=w["top"] + y, bottom=w["bottom"] + y))
        y += im.height
    case["image"] = os.path.join(tmp, "joined.png")
    out.save(case["image"])
    case["words"] = json.dumps(words)
    case["layout"]["pages"] = meta


# ------------------------------------------------------------------ reading bars


def _key(n) -> list[tuple]:
    return [(Fraction(n.offset).limit_denominator(96), p.midi, Fraction(n.quarterLength).limit_denominator(96))
            for p in (n.pitches if n.isChord else [n.pitch])]


def _bars_of(stream_bars) -> list[list[tuple]]:
    return [sorted(k for n in bar for k in _key(n)) for bar in stream_bars]


def _sung(n) -> bool:
    """A note that takes time in the normal rhythm: not a grace note, not a small (cue) note
    printed for one verse's rhythm."""
    return not n.duration.isGrace and getattr(n.style, "noteSize", None) != "cue"


def gt_bars(path: str, gt_codes: list) -> dict[str, list[list[tuple]]]:
    """{voice code: [sorted (onset in bar, midi, length) per bar]} from the answer key."""
    s = m21.converter.parse(path)
    out = {}
    for part, codes in zip(s.parts, gt_codes):
        if not codes:
            continue
        meas = list(part.getElementsByClass("Measure"))
        vids = sorted({str(v.id) for mm in meas for v in mm.voices}, key=lambda x: (len(x), x))
        if len(codes) == 1:
            out[codes[0]] = _bars_of([[n for n in mm.flatten().notes if _sung(n)] for mm in meas])
            continue
        if not vids:  # two singers' notes written as chords: can't tell them apart, not scored
            continue
        for vid, code in zip(vids, codes):
            out[code] = _bars_of([[n for v in mm.voices if str(v.id) == vid for n in v.notes
                                   if _sung(n)] for mm in meas])
    return out


def _ed(a: list, b: list) -> int:
    d = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(b) + 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (a[i - 1] != b[j - 1]))
    return d[-1]


def _syllables(part) -> list[str]:
    return [n.lyrics[0].text.strip().lower() for n in part.recurse().notes if n.lyrics and n.lyrics[0].text]


def lyric_scores(gt_path: str, gt_codes: list, out_path: str, voices: list[dict]) -> dict[str, tuple[int, int]]:
    """{voice code: (syllables of the answer key, edits to get there from the reading)} for
    voices whose answer key has lyrics (first verse, compared as a sequence)."""
    gt = {}
    for part, codes in zip(m21.converter.parse(gt_path).parts, gt_codes):
        if codes and _syllables(part):
            gt[codes[0]] = _syllables(part)
    got = {v["code"]: _syllables(p) for p, v in zip(m21.converter.parse(out_path).parts, voices)}
    return {c: (len(g), _ed(g, got.get(c, []))) for c, g in gt.items()}


def _plain(t: str) -> str:
    return "".join(c for c in t.lower() if c.isalpha() or c in "'’").replace("’", "'")


def lyric_key_scores(key: dict, out_path: str, voices: list[dict]) -> dict[str, tuple[int, int]]:
    """{"S v1": (syllables in the key, edits)} for a private case's own lyric key."""
    import xml.etree.ElementTree as ET  # noqa: PLC0415
    parts = ET.parse(out_path).getroot().findall("part")
    out = {}
    for code, verses in key.items():
        # a voice split into sub-parts (S1 / S2) is scored by its top one, as in read_bars
        part = next((p for p, v in zip(parts, voices) if v["code"] == code), None) or next(
            (p for p, v in zip(parts, voices) if v["code"] == code + "1"), None)
        for verse, text in verses.items():
            want = [_plain(t) for t in text.split() if _plain(t)]
            got = []
            if part is not None:
                for n in part.iter("note"):
                    for ly in n.findall("lyric"):
                        if ly.get("number", "1") == str(verse) and _plain(ly.findtext("text") or ""):
                            got.append(_plain(ly.findtext("text")))
            out[f"{code} v{verse}"] = (len(want), _ed(want, got))
    return out


def read_bars(path: str, voices: list[dict]) -> dict[str, tuple[str, list[list[tuple]]]]:
    """{voice code: (part id, bars)} from full.musicxml. A voice split into sub-parts
    (T1 / T2 where the answer key has one T) is scored by its top sub-part."""
    s = m21.converter.parse(path)
    out = {}
    for part, v in zip(s.parts, voices):
        code = v["code"]
        meas = list(part.getElementsByClass("Measure"))
        bars = _bars_of([[n for v_ in (mm.voices or [mm]) for n in v_.notes if _sung(n)] for mm in meas])
        out[code] = (v["id"], bars)
        if len(code) == 2 and code[0] in "SATB" and code[1] == "1":
            out.setdefault(code[0], (v["id"], bars))
    return out


def candidate_bars(full: str, cands: str) -> dict[tuple[str, int], list[list[tuple]]]:
    """{(part id, bar): [notes of each reading]} from candidates.json (the "Check bars" choices):
    each reading's <measure> is put in place of the bar in full.musicxml and read back."""
    if not os.path.exists(cands):
        return {}
    out: dict[tuple[str, int], list[list[tuple]]] = {}
    for b in json.load(open(cands)).get("bars", []):
        keys = []
        for rd in b.get("readings", []):
            sc = ET.parse(full).getroot()
            part = next(p for p in sc.findall("part") if p.get("id") == b["part"])
            meas = part.findall("measure")
            old = meas[b["measure"]]
            new = ET.fromstring(rd["xml"])
            if old.find("attributes") is not None and new.find("attributes") is None:
                new.insert(0, old.find("attributes"))
            part.insert(list(part).index(old), new)
            part.remove(old)
            with tempfile.NamedTemporaryFile("wb", suffix=".musicxml", delete=False) as f:
                f.write(ET.tostring(sc))
            try:
                parts = list(m21.converter.parse(f.name).parts)
                idx = [p.get("id") for p in sc.findall("part")].index(b["part"])
                mm = list(parts[idx].getElementsByClass("Measure"))[b["measure"]]
                keys.append(_bars_of([[n for v in (mm.voices or [mm]) for n in v.notes if _sung(n)]])[0])
            except Exception:  # noqa: BLE001  a reading that doesn't parse can't be the right one
                keys.append(None)
            finally:
                os.remove(f.name)
        out[b["part"], b["measure"]] = keys
    return out


def flags(full: str, positions: str) -> tuple[dict[tuple[str, int], list[str]], int, set[int]]:
    """{(part id, bar): reasons} as ScoreEditor.issues() flags them on the phone; bar count;
    bars where some voice doesn't add up to the time signature (or to the other voices)."""
    sc = ET.parse(full).getroot()
    lengths, sounding, nominal = {}, {}, {}
    parts = [p.get("id") for p in sc.findall("part")]
    bars = 0
    for part in sc.findall("part"):
        pid = part.get("id")
        div, cur, seen_time = 1, Fraction(4), False
        for mi, mm in enumerate(part.findall("measure")):
            for a in mm.findall("attributes"):
                div = int(a.findtext("divisions") or div)
                if a.find("time") is not None and a.findtext("time/beats", "").isdigit():
                    cur = Fraction(4 * int(a.findtext("time/beats")), int(a.findtext("time/beat-type")))
                    seen_time = True
            if seen_time:  # the bar length from the first part that has a time signature
                nominal.setdefault(mi, cur)
            bars = max(bars, mi + 1)
            t = end = snd = 0
            for el in mm:
                if el.tag == "backup":
                    t -= int(el.findtext("duration"))
                elif el.tag == "forward":
                    t += int(el.findtext("duration"))
                elif el.tag == "note" and el.find("chord") is None and el.find("grace") is None:
                    t += int(el.findtext("duration") or 0)
                    end = max(end, t)
                    if el.find("rest") is None:
                        snd = max(snd, t)
            lengths[pid, mi] = Fraction(end, div)
            sounding[pid, mi] = Fraction(snd, div)
    out: dict[tuple[str, int], list[str]] = defaultdict(list)
    off = set()
    for mi in range(bars):
        full_len = nominal.get(mi, Fraction(4))
        longest = max(lengths.get((p, mi), 0) for p in parts)
        too_long = [p for p in parts if lengths.get((p, mi), 0) > full_len]
        culprits = {p for p in too_long if sounding.get((p, mi), 0) > full_len}
        padded = set(too_long) - culprits if culprits else set()
        for p in parts:
            ln = lengths.get((p, mi), 0)
            if p in padded:
                continue
            if ln > full_len:
                out[p, mi].append("too many beats")
            elif ln < min(longest, full_len):
                out[p, mi].append("fewer beats than the others")
        # A part with nothing at all in the bar (not singing in this system) doesn't count
        if any(lengths.get((p, mi), 0) not in (0, full_len) for p in parts):
            off.add(mi)
            if os.environ.get("SCOREBOARD_DEBUG"):
                print("    off bar", mi, "nominal", full_len, {p: str(lengths.get((p, mi), 0)) for p in parts})
    pos = json.load(open(positions))
    for pid, notes in pos.get("notes", {}).items():
        for n in notes:
            if n.get("conf", 1.0) < UNSURE:
                out[pid, n["measure"]].append("unsure note")
    return out, bars, off


def _align(gbars: list, pbars: list, shift: int) -> list[tuple[int, int, bool]]:
    """(answer-key bar, read bar, same) pairs at a shift. The app joins a bar split over a line
    break (choirscan/multirest.py) where an answer key may keep its two halves as two bars
    (Bach chorales split bars at a fermata): a read bar that is two answer-key bars laid end to
    end counts both right, and the bars after it shift by one."""
    out, i = [], 0
    while i < len(gbars):
        j = i + shift
        g = gbars[i]
        same = 0 <= j < len(pbars) and pbars[j] == g
        if not same and g and i + 1 < len(gbars) and 0 <= j < len(pbars):
            end = max(o + d for o, _, d in g)
            joined = sorted(g + [(o + end, p, d) for o, p, d in gbars[i + 1]])
            # The same rhythm (a wrong pitch in a joined bar still counts as joined): each half is scored on its own
            if [(o, d) for o, _, d in pbars[j]] == [(o, d) for o, _, d in joined]:
                first = [n for n in pbars[j] if n[0] < end]
                second = [(o - end, p, d) for o, p, d in pbars[j] if o >= end]
                out += [(i, j, first == g), (i + 1, j, second == gbars[i + 1])]
                i += 2
                shift -= 1
                continue
        out.append((i, j, same))
        i += 1
    return out


def compare(gt: dict, got: dict, flagged: dict, choices: dict | None = None) -> dict:
    """Per voice: bars right / wrong, and how many of each the app flagged. Bars are matched
    by number, trying a shift of up to two bars (a shift itself is reported), and allowing for
    split bars the app joined (see _align)."""
    res = {}
    for code, gbars in gt.items():
        if code not in got:
            res[code] = dict(bars=len(gbars), right=0, wrong=len(gbars), wrong_flagged=0, right_flagged=0,
                             shift=None, missing=True, wrong_bars=list(range(len(gbars))))
            continue
        pid, pbars = got[code]
        best = None
        for shift in (0, -1, 1, -2, 2):
            right = sum(1 for _, _, same in _align(gbars, pbars, shift) if same)
            if best is None or right > best[1]:
                best = (shift, right)
        shift = best[0]
        r = dict(bars=len(gbars), right=0, wrong=0, wrong_flagged=0, right_flagged=0, shift=shift, wrong_bars=[],
                 wrong_offered=0, wrong_choice_right=0, right_offered=0)
        for i, j, ok in _align(gbars, pbars, shift):
            g = gbars[i]
            fl = bool(flagged.get((pid, j)))
            if ok:
                r["right"] += 1
                r["right_flagged"] += fl
                r["right_offered"] += bool((choices or {}).get((pid, j)))
            else:
                r["wrong"] += 1
                r["wrong_flagged"] += fl
                r["wrong_bars"].append(i)
                offered = (choices or {}).get((pid, j))
                if offered:
                    r["wrong_offered"] += 1
                    r["wrong_choice_right"] += any(k == g for k in offered)
                if args.show:
                    def fmt(b):
                        return " ".join(f"{float(o):g}:{p}/{float(d):g}" for o, p, d in b)
                    print(f"    {code} bar {i}: want {fmt(g)}\n    {' ' * len(code)} {' ' * len(str(i))}     got  "
                          f"{fmt(pbars[j]) if 0 <= j < len(pbars) else '(none)'}{'  [flagged]' if fl else ''}")
                    for k in (choices or {}).get((pid, j)) or []:
                        print(f"      choice {fmt(k) if k is not None else '(unreadable)'}")
        res[code] = r
    return res


# ------------------------------------------------------------------ run


def meters_of(path: str) -> list[str]:
    """The time signature in force in every bar of the first part ("2/4")."""
    import xml.etree.ElementTree as ET  # noqa: PLC0415
    out, cur = [], None
    part = ET.parse(path).getroot().find("part")
    for m in part.findall("measure"):
        t = m.find("attributes/time")
        if t is not None:
            cur = f'{t.findtext("beats")}/{t.findtext("beat-type")}'
        out.append(cur)
    return out


def run(case: dict) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        if "pages" in case:
            _join(case, tmp)
        t = time.time()
        r = json.loads(app.recognize(case["image"], json.dumps(case["layout"]), case["words"], tmp))
        secs = time.time() - t
        if args.keep and r.get("ok"):
            import shutil  # noqa: PLC0415
            os.makedirs(args.keep, exist_ok=True)
            shutil.copy(r["path"], os.path.join(args.keep, case["name"].replace("/", "__") + ".musicxml"))
        if not r.get("ok"):
            return dict(name=case["name"], set=case["set"], error=r.get("error"), secs=secs)
        fl, nbars, off = flags(r["path"], os.path.join(tmp, "positions.json"))
        inner = [i for i in range(1, nbars - 1) if i not in set(case.get("bars_off", []))]
        out = dict(name=case["name"], set=case["set"], secs=round(secs, 1), bars=nbars,
                   bars_add_up=sum(1 for i in inner if i not in off), inner_bars=len(inner),
                   flagged_voice_bars=len([k for k, v in fl.items() if v]),
                   voice_bars=nbars * len(r["voices"]))
        if case.get("meters"):
            got = meters_of(r["path"])
            out["meters_checked"] = len(case["meters"])
            out["meters_wrong"] = {b: got[int(b)] if int(b) < len(got) else None
                                   for b, want in case["meters"].items()
                                   if int(b) >= len(got) or got[int(b)] != want}
        if case.get("bar_count"):
            out["bar_count"] = (case["bar_count"], nbars)
        if case.get("lyrics"):
            out["lyrics"] = lyric_key_scores(case["lyrics"], r["path"], r["voices"])
        if case.get("gt"):
            out["voices"] = compare(gt_bars(case["gt"], case["gt_codes"]), read_bars(r["path"], r["voices"]), fl,
                                    candidate_bars(r["path"], os.path.join(tmp, "candidates.json")))
            out["lyrics"] = lyric_scores(case["gt"], case["gt_codes"], r["path"], r["voices"])
        return out


def pct(a, b):
    return f"{a / b:6.1%}" if b else "     -"


cases = [] if args.no_public else public_cases()
if args.private and os.path.isdir(args.private):
    cases += private_cases(args.private)
cases = [c for c in cases if args.only in c["name"]]
results = []
print(f"{'case':38s} {'bars right':>10s} {'wrong':>6s} {'unflagged':>9s} {'add up':>7s} {'flagged':>8s}  per voice")
for case in cases:
    res = run(case)
    results.append(res)
    if res.get("error"):
        print(f"{case['name']:38s} ERROR {res['error'][:80]}")
        continue
    v = res.get("voices", {})
    tb = sum(x["bars"] for x in v.values())
    tr = sum(x["right"] for x in v.values())
    tw = sum(x["wrong"] for x in v.values())
    tu = sum(x["wrong"] - x["wrong_flagged"] for x in v.values())
    per = " ".join(f"{c}={x['right']}/{x['bars']}" + (f"(shift {x['shift']})" if x.get("shift") else "")
                   for c, x in v.items())
    print(f"{case['name']:38s} {pct(tr, tb) if v else '     -':>10s} {tw if v else '-':>6} {tu if v else '-':>9} "
          f"{pct(res['bars_add_up'], res['inner_bars']):>7s} {pct(res['flagged_voice_bars'], res['voice_bars']):>8s}  "
          f"{per}  {res['secs']:.0f}s")
    if case.get("lyrics") and res.get("lyrics"):
        print(f"{'':38s} lyrics " + ", ".join(f"{k} {n - e}/{n}" for k, (n, e) in res["lyrics"].items()))
    if res.get("meters_checked"):
        wrong = res["meters_wrong"]
        print(f"{'':38s} time signatures {res['meters_checked'] - len(wrong)}/{res['meters_checked']} right"
              + "".join(f"; bar index {b} read {g}, want {case['meters'][b]}" for b, g in wrong.items()))


def totals(rows):
    v = [x for r in rows for x in r.get("voices", {}).values()]
    return dict(cases=len(rows), errors=sum(1 for r in rows if r.get("error")),
                voice_bars=sum(x["bars"] for x in v), right=sum(x["right"] for x in v),
                wrong=sum(x["wrong"] for x in v), wrong_unflagged=sum(x["wrong"] - x["wrong_flagged"] for x in v),
                right_flagged=sum(x["right_flagged"] for x in v),
                wrong_offered=sum(x.get("wrong_offered", 0) for x in v),
                wrong_choice_right=sum(x.get("wrong_choice_right", 0) for x in v),
                right_offered=sum(x.get("right_offered", 0) for x in v),
                inner_bars=sum(r.get("inner_bars", 0) for r in rows),
                bars_add_up=sum(r.get("bars_add_up", 0) for r in rows),
                syllables=sum(n for r in rows for n, _ in r.get("lyrics", {}).values()),
                syllable_edits=sum(e for r in rows for _, e in r.get("lyrics", {}).values()))


print()
summary = {}
for name, sel in [("public", [r for r in results if r["set"] == "public"]),
                  ("private", [r for r in results if r["set"] == "private"])]:
    if not sel:
        continue
    t = totals(sel)
    summary[name] = t
    print(f"{name:8s} cases={t['cases']} errors={t['errors']}  bars right {pct(t['right'], t['voice_bars'])} "
          f"({t['right']}/{t['voice_bars']} voice-bars)  wrong unflagged {pct(t['wrong_unflagged'], t['voice_bars'])} "
          f"({t['wrong_unflagged']})  false alarms {pct(t['right_flagged'], t['right'])}  "
          f"bars add up {pct(t['bars_add_up'], t['inner_bars'])}")
    if t["syllables"]:
        print(f"         lyrics: {pct(max(0, t['syllables'] - t['syllable_edits']), t['syllables'])} of "
              f"{t['syllables']} syllables right (edit distance; first verse, or the verses in a private key)")
    if t["wrong_offered"]:
        print(f"         wrong bars with choices offered: {t['wrong_offered']}, right reading among them: "
              f"{t['wrong_choice_right']} ({pct(t['wrong_choice_right'], t['wrong'])} of wrong bars); "
              f"right bars offered for checking: {t['right_offered']}")

if args.json:
    json.dump({"summary": summary, "cases": results}, open(args.json, "w"), indent=1, default=str)

ok = True
pub = {r["name"]: r for r in results if r["set"] == "public" and "voices" in r}
if os.path.exists(FLOOR):  # checked before --update too, so it can't hide a drop
    floor = json.load(open(FLOOR))
    for n, r in pub.items():
        if n not in floor:
            continue
        right = sum(x["right"] for x in r["voices"].values())
        unfl = sum(x["wrong"] - x["wrong_flagged"] for x in r["voices"].values())
        if right < floor[n]["right"] or unfl > floor[n]["wrong_unflagged"]:
            print(f"WORSE: {n}: right {right} (floor {floor[n]['right']}), "
                  f"wrong unflagged {unfl} (floor {floor[n]['wrong_unflagged']})")
            ok = False
        lyr = sum(n - e for n, e in r.get("lyrics", {}).values())
        if lyr < floor[n].get("syllables_right", 0):
            print(f"WORSE: {n}: lyric syllables right {lyr} (floor {floor[n]['syllables_right']})")
            ok = False
        chosen = sum(x.get("wrong_choice_right", 0) for x in r["voices"].values())
        # a bar now read right leaves the wrong bars, so count it with the right choices
        if right + chosen < floor[n]["right"] + floor[n].get("choice_right", 0):
            print(f"WORSE: {n}: right reading among the choices for {chosen} wrong bars "
                  f"(floor {floor[n]['choice_right']})")
            ok = False
    for r in results:
        if r.get("meters_wrong"):
            print(f"WRONG TIME SIGNATURE: {r['name']}: {r['meters_wrong']}")
            ok = False
        if r.get("bar_count") and r["bar_count"][0] != r["bar_count"][1]:
            print(f"WRONG BAR COUNT: {r['name']}: read {r['bar_count'][1]} bars, want {r['bar_count'][0]}")
            ok = False
        if r["set"] == "public" and r.get("error"):
            print(f"ERROR: {r['name']}")
            ok = False
if args.update and ok and pub and not args.only:
    old = json.load(open(FLOOR)) if os.path.exists(FLOOR) else {}
    new = {}
    for n, r in pub.items():
        right = sum(x["right"] for x in r["voices"].values())
        unfl = sum(x["wrong"] - x["wrong_flagged"] for x in r["voices"].values())
        chosen = sum(x.get("wrong_choice_right", 0) for x in r["voices"].values())
        o = old.get(n, {})
        best = max(right, o.get("right", 0))
        lyr = sum(k - e for k, e in r.get("lyrics", {}).values())
        new[n] = {"right": best, "wrong_unflagged": min(unfl, o.get("wrong_unflagged", unfl)),
                  "syllables_right": max(lyr, o.get("syllables_right", 0)),
                  "choice_right": max(right + chosen - best, o.get("choice_right", 0) + o.get("right", 0) - best, 0)}
    json.dump(new, open(FLOOR, "w"), indent=1, sort_keys=True)
    print("floors written to", FLOOR)
print("PASS: scoreboard" if ok else "FAIL: scoreboard")
sys.exit(0 if ok else 1)
