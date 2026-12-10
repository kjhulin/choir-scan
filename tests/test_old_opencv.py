"""Imitates the phone's OpenCV 4.5.1, which raises "new style getargs format but argument
is not a tuple" when a Size/Point is given as a numpy array or list, then runs one
recognition end to end. Run with --models DIR (as run_tests.py)."""
import argparse, functools, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))
sys.path.insert(0, HERE)
ap = argparse.ArgumentParser(); ap.add_argument("--models", required=True); args = ap.parse_args()

import cv2, numpy as np  # noqa: E401,E402

def strict(fn):
    @functools.wraps(fn)
    def w(*a, **k):
        for v in list(a) + list(k.values()):
            if (isinstance(v, np.ndarray) and v.ndim == 1 and v.size <= 4) or (
                isinstance(v, list) and 0 < len(v) <= 4 and all(isinstance(x, (int, float, np.number)) for x in v)):
                raise SystemError("new style getargs format but argument is not a tuple")
        return fn(*a, **k)
    return w

for name in dir(cv2):
    f = getattr(cv2, name)
    if name[:1].islower() and type(f).__name__ == "builtin_function_or_method":
        setattr(cv2, name, strict(f))

import onnxruntime  # noqa: E402,F401
from fake_bridge import FakeBridge  # noqa: E402
from choirscan import app  # noqa: E402
app.setup(args.models, FakeBridge())
img = os.path.join(HERE, "data", "img", "bwv144.6_closed_photo.jpg")
words = open(img.rsplit(".", 1)[0] + ".words.json").read()  # also runs the hyphen search on the image
r = json.loads(app.recognize(img, json.dumps({"staves": [["S", "A"], ["T", "B"]]}), words, os.path.join(HERE, "out", "old_opencv")))
assert r["ok"], r.get("trace")
assert all(v["notes"] > 10 for v in r["voices"]), r["voices"]
print("PASS: runs with OpenCV 4.5-style argument checks", r["measures"], "bars")
