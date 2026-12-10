"""Stores homr's model outputs for the test images so CI doesn't run the networks again.

Almost all of the recognition tests' time is the two neural networks: the segmentation
net that finds staff lines and noteheads, and the transformer that reads each staff. Their
results depend only on their input pixels and the model files, so with
CHOIRSCAN_INFER_CACHE=<dir> each result is saved under a hash of exactly that input, and a
later run with the same input loads it instead of running the network.

Everything else (our staff detection and grouping, voices, lyrics, rhythm repair,
positions, MusicXML) still runs for real. A change to anything that feeds the networks
(image handling, cropping, dewarping, the banded segmentation in compat.py, homr's
inference code) changes their input or the cache's version key, so those images run the
networks again. Set CHOIRSCAN_INFER_CACHE_OFF=1, or leave CHOIRSCAN_INFER_CACHE unset, to
run every network call.
"""
from __future__ import annotations

import hashlib
import os
import pickle
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PY = os.path.join(HERE, "..", "app", "src", "main", "python")

# Code that runs inside the cached calls: a change to any of it makes every entry stale
_INSIDE = [
    "choirscan/compat.py",
    "homr/segmentation/inference_segnet.py",
    "homr/segmentation/config.py",
    "homr/transformer/staff2score.py",
    "homr/transformer/encoder_inference.py",
    "homr/transformer/decoder_inference.py",
    "homr/transformer/configs.py",
    "homr/transformer/vocabulary.py",
]
stats = {"hit": 0, "miss": 0}


def _version(models_dir: str) -> bytes:
    h = hashlib.sha256(b"v1")
    for rel in _INSIDE:
        with open(os.path.join(PY, rel), "rb") as f:
            h.update(rel.encode() + f.read())
    for name in sorted(os.listdir(models_dir)) if os.path.isdir(models_dir) else []:
        h.update(f"{name}:{os.path.getsize(os.path.join(models_dir, name))}".encode())
    return h.digest()


def _key(version: bytes, kind: str, *arrays) -> str:
    import numpy as np  # noqa: PLC0415

    h = hashlib.sha256(version + kind.encode())
    for a in arrays:
        a = np.ascontiguousarray(a)
        h.update(f"{a.dtype}{a.shape}".encode())
        h.update(a.tobytes())
    return h.hexdigest()


def _load(root: str, key: str):
    path = os.path.join(root, key[:2], key + ".pkl")
    try:
        with open(path, "rb") as f:
            return pickle.load(f)
    except (OSError, EOFError, pickle.UnpicklingError):
        return None


def _save(root: str, key: str, value) -> None:
    folder = os.path.join(root, key[:2])
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder)
    with os.fdopen(fd, "wb") as f:
        pickle.dump(value, f, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(tmp, os.path.join(folder, key + ".pkl"))


def install(models_dir: str) -> None:
    """Wraps homr's two network calls; call after app.setup() (homr must be imported)."""
    root = os.environ.get("CHOIRSCAN_INFER_CACHE", "")
    if not root or os.environ.get("CHOIRSCAN_INFER_CACHE_OFF"):
        return
    import numpy as np  # noqa: PLC0415
    import homr.segmentation.inference_segnet as segnet  # noqa: PLC0415
    from homr.transformer.staff2score import Staff2Score  # noqa: PLC0415

    if getattr(segnet.inference, "_infer_cache", False):
        return
    version = _version(models_dir)
    root = os.path.expanduser(root)
    os.makedirs(root, exist_ok=True)

    def cache_masks(run, kind):
        def inference(image_org, *args, **kwargs):
            key = _key(version, f"{kind}{args}{sorted(kwargs.items())}", image_org)
            hit = _load(root, key)
            if hit is not None:
                stats["hit"] += 1
                # stored bit-packed: the masks are 0/1 and a page's masks are tens of MB unpacked
                return tuple(np.unpackbits(p, count=n).reshape(s).astype(d) for p, n, s, d in hit)
            stats["miss"] += 1
            out = run(image_org, *args, **kwargs)
            if all(np.array_equal(m, m.astype(bool)) for m in out):
                _save(root, key, [(np.packbits(m.astype(bool)), m.size, m.shape, m.dtype) for m in out])
            return out

        inference._infer_cache = True  # type: ignore[attr-defined]
        return inference

    # compat.py's banded segmentation, and the one pass over the whole image under it
    # (test_multipage.py checks that the two agree)
    banded = segnet.inference
    cached = cache_masks(banded, "segnet")
    cached._choirscan_banded = getattr(banded, "_choirscan_banded", False)  # type: ignore[attr-defined]
    if hasattr(banded, "__wrapped__"):
        cached.__wrapped__ = cache_masks(banded.__wrapped__, "segnet-whole")  # type: ignore[attr-defined]
    segnet.inference = cached

    predict = Staff2Score.predict

    def cached_predict(self, image):
        key = _key(version, "tromr", image)
        hit = _load(root, key)
        if hit is not None:
            stats["hit"] += 1
            return hit
        stats["miss"] += 1
        out = predict(self, image)
        _save(root, key, out)
        return out

    Staff2Score.predict = cached_predict  # type: ignore[method-assign]

    import atexit  # noqa: PLC0415

    def report() -> None:
        print(f"[infer cache] {stats['hit']} reused, {stats['miss']} run", flush=True)
        if stats["miss"]:
            open(os.path.join(root, ".new"), "w").close()  # CI saves the cache only when it grew

    atexit.register(report)
