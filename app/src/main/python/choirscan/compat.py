"""Shims so upstream homr runs on Chaquopy (Python 3.10, numpy 1.26, OpenCV 4.5)."""
import sys, types, typing
import cv2

if "cv2.typing" not in sys.modules:
    class _AnyMod(types.ModuleType):
        def __getattr__(self, name):
            return typing.Any
    m = _AnyMod("cv2.typing")
    sys.modules["cv2.typing"] = m
    cv2.typing = m

# typing.Self / typing.override etc. (3.11+)
import typing_extensions as te
for _n in ("Self", "override", "assert_never", "Never", "LiteralString", "NotRequired", "Required", "TypeAlias", "Unpack"):
    if not hasattr(typing, _n) and hasattr(te, _n):
        setattr(typing, _n, getattr(te, _n))

# Optional upstream deps we don't use on device (PDFs are rendered by Android,
# titles are not needed). Stub them so homr's modules import.
for _name in ("pypdfium2", "rapidocr", "rapidocr.utils", "rapidocr.utils.output", "requests"):
    try:
        __import__(_name)
    except ImportError:
        class _Stub(types.ModuleType):
            def __getattr__(self, attr):
                if attr.startswith("__"):
                    raise AttributeError(attr)
                modname = self.__name__
                class _Unavailable:
                    def __init__(self, *a, **k):
                        raise RuntimeError(f"{modname}.{attr} is not available on device")
                return _Unavailable
        _stub = _Stub(_name)
        _stub.__path__ = []  # a package, so "from rapidocr.utils.output import ..." finds the stubs
        sys.modules[_name] = _stub


# OpenCV 4.5 (the build available for the phone) only accepts a plain tuple where a
# Size or Point is expected; homr passes numpy arrays and lists, which newer OpenCV
# accepts. Wrap the cv2 functions so short 1-D numeric arrays/lists become tuples of
# Python numbers. Images and point sets are never 1-D with 4 or fewer values.
import functools as _functools

import numpy as _np


def _to_plain(value):
    if isinstance(value, _np.ndarray) and value.ndim == 1 and 0 < value.size <= 4 and value.dtype.kind in "iuf":
        return tuple(v.item() for v in value)
    if isinstance(value, list) and 0 < len(value) <= 4 and all(
        isinstance(v, (int, float, _np.integer, _np.floating)) and not isinstance(v, bool) for v in value
    ):
        return tuple(v.item() if isinstance(v, _np.generic) else v for v in value)
    if isinstance(value, tuple) and 0 < len(value) <= 4 and any(isinstance(v, _np.generic) for v in value):
        return tuple(v.item() if isinstance(v, _np.generic) else v for v in value)
    return value


def _wrap(fn):
    @_functools.wraps(fn)
    def wrapper(*args, **kwargs):
        return fn(*[_to_plain(a) for a in args], **{k: _to_plain(v) for k, v in kwargs.items()})

    wrapper._choirscan_wrapped = True  # type: ignore[attr-defined]
    return wrapper


if not getattr(cv2, "_choirscan_wrapped", False):
    for _name in dir(cv2):
        _fn = getattr(cv2, _name)
        if (
            _name[:1].islower()
            and callable(_fn)
            and not isinstance(_fn, (type, types.ModuleType))
            and not getattr(_fn, "_choirscan_wrapped", False)
        ):
            setattr(cv2, _name, _wrap(_fn))
    cv2._choirscan_wrapped = True


# Long scores (several pages joined into one tall image) would need about 60 bytes per pixel
# while homr's segmentation runs: every patch's output is kept until the end. Run it in
# horizontal bands instead and keep only the five uint8 masks for the whole image. Bands
# start on the patch grid and overlap by two patches each side, so every kept row sees the
# same patches as in one pass and the masks come out identical.
_BAND = 2560  # rows per band, a multiple of the 160-row step
_KEEP_MARGIN = 320  # rows dropped at each inner band edge (two steps)


def _banded(inference):
    @_functools.wraps(inference)
    def run(image_org, use_gpu_inference, batch_size, step_size, win_size):
        h = image_org.shape[0]
        step = step_size if step_size > 0 else win_size // 2
        band = max(_BAND // step, 4) * step
        margin = max(_KEEP_MARGIN // step, 2) * step
        if h <= band + 2 * margin or band - 2 * margin <= 0:
            return inference(image_org, use_gpu_inference, batch_size, step_size, win_size)
        masks = None
        y0 = 0
        while True:
            # The last band runs to the bottom and is never shorter than a band
            last = h - y0 <= 2 * band - 2 * margin
            y1 = h if last else y0 + band
            out = inference(image_org[y0:y1], use_gpu_inference, batch_size, step_size, win_size)
            if masks is None:
                masks = [_np.zeros((h,) + m.shape[1:], dtype=m.dtype) for m in out]
            keep0 = 0 if y0 == 0 else margin
            keep1 = (y1 - y0) if last else (y1 - y0 - margin)
            for full, part in zip(masks, out):
                full[y0 + keep0 : y0 + keep1] = part[keep0:keep1]
            if last:
                break
            y0 += band - 2 * margin
        return tuple(masks)

    run._choirscan_banded = True  # type: ignore[attr-defined]
    return run


try:
    import homr.segmentation.inference_segnet as _segnet

    if not getattr(_segnet.inference, "_choirscan_banded", False):
        _segnet.inference = _banded(_segnet.inference)
except ImportError:  # homr not on the path (unit tests of other modules)
    pass
