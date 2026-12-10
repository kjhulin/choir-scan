"""How often the note-range check (choirscan/ranges.py) flags labels: on each score read with
its right labels (should be 0) and with S<->A and T<->B swapped (the more caught the better).

  python tests/eval_label_ranges.py <score folder with expected.json> ...
"""
import json, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'app', 'src', 'main', 'python')); sys.path.insert(0, HERE)
from PIL import Image
from fake_bridge import FakeBridge
from choirscan import app
app.setup(os.path.expanduser('~/.cache/choirscan-models'), FakeBridge())
SW = {"S": "A", "A": "S", "T": "B", "B": "T"}
def swap(lab):
    return [[[SW.get(c[:1], c[:1]) + c[1:] for c in x] for x in row] for row in lab]
for folder in sys.argv[1:]:
    exp = json.load(open(os.path.join(folder, 'expected.json')))
    if 'image' in exp:
        joined = os.path.join(folder, exp['image']); words = json.load(open(os.path.join(folder, exp['words'])))
        meta = [dict(path=os.path.join(folder, p['file']), left=p['left'], top=p['top'], scale=p['scale']) for p in exp.get('placements', [])]
    else:
        ims = [Image.open(os.path.join(folder, p)).convert('L') for p in exp['pages']]
        out = Image.new('L', (max(i.width for i in ims), sum(i.height for i in ims)), 255)
        words, meta, y = [], [], 0
        for p, im in zip(exp['pages'], ims):
            path = os.path.join(folder, p); out.paste(im, (0, y))
            meta.append({"path": path, "left": 0, "top": y, "scale": 1.0})
            wp = path.rsplit('.', 1)[0] + '.words.json'
            for w in json.load(open(wp)) if os.path.exists(wp) else []:
                words.append(dict(w, top=w['top'] + y, bottom=w['bottom'] + y))
            y += im.height
        joined = tempfile.mktemp(suffix='.png'); out.save(joined)
    lay = {"staves": [["S"], ["A"], ["T"], ["B"]]}
    if meta: lay['pages'] = meta
    d = json.loads(app.detect(joined, json.dumps(lay), json.dumps(words)))
    truth = exp['labels']
    if [len(r) for r in d['labels']] != [len(r) for r in truth]:
        print(os.path.basename(folder), 'SKIP systems differ'); continue
    for name, lab in (('truth', truth), ('swapped', swap(truth))):
        r = json.loads(app.recognize(joined, json.dumps(dict(lay, systems=lab)), json.dumps(words), tempfile.mkdtemp()))
        checks = r.get('labelChecks', r.get('error'))
        sung = sum(1 for row in lab for x in row if len(x) == 1 and x[0][:1] in 'SATB')
        print(os.path.basename(folder), name, 'sung single staves', sung, 'flags', len(checks) if isinstance(checks, list) else checks, [ (c['system'], c['line'], c['label'], c['suggest'], c['median']) for c in checks][:6] if isinstance(checks, list) else '', flush=True)
