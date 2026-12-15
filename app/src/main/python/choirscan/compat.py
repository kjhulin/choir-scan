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
for _name in ("pypdfium2", "rapidocr", "requests"):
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
        sys.modules[_name] = _Stub(_name)


# OpenCV 4.5 (the build available for the phone) only accepts a plain tuple where a
# Size or Point is expected; homr passes numpy arrays and lists, which newer OpenCV
# accepts. Wrap the cv2 functions so short 1-D numeric arrays/lists become tuples of
# Python numbers. Images and point sets are never 1-D with 4 or fewer values.
import functools as _functools

import numpy as _np


_PASS = (int, float, str, bool, type(None))


def _to_plain(value):
    if type(value) in _PASS:  # most arguments; skips the checks below (called ~100k times a page)
        return value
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
        if kwargs:
            return fn(*[_to_plain(a) for a in args], **{k: _to_plain(v) for k, v in kwargs.items()})
        return fn(*[_to_plain(a) for a in args])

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


# Progress while the staff finder (homr's segnet) runs, the longest quiet stretch of a reading: set
# segnet_progress to a callable taking 0..1 and it is called after each batch of patches.
segnet_progress = None
_seg = {"total": 0, "done": 0}


def _patches(h: int, w: int, step: int, win: int) -> int:
    return len(range(0, max(h, win), step)) * len(range(0, max(w, win), step))


def _counted(run_batch):
    @_functools.wraps(run_batch)
    def run(self, input_data):
        out = run_batch(self, input_data)
        _seg["done"] += int(input_data.shape[0])
        hook = segnet_progress
        if hook is not None and _seg["total"] > 0:
            try:
                hook(min(1.0, _seg["done"] / _seg["total"]))
            except Exception:  # noqa: BLE001 - progress must never break a reading
                pass
        return out

    run._choirscan_counted = True  # type: ignore[attr-defined]
    return run


def _banded(inference):
    @_functools.wraps(inference)
    def run(image_org, use_gpu_inference, batch_size, step_size, win_size):
        h = image_org.shape[0]
        step = step_size if step_size > 0 else win_size // 2
        band = max(_BAND // step, 4) * step
        margin = max(_KEEP_MARGIN // step, 2) * step
        w = image_org.shape[1]
        if h <= band + 2 * margin or band - 2 * margin <= 0:
            _seg.update(total=_patches(h, w, step, win_size), done=0)
            return inference(image_org, use_gpu_inference, batch_size, step_size, win_size)
        # The bands, worked out first so progress knows the whole job
        bands = []
        y0 = 0
        while True:
            # The last band runs to the bottom and is never shorter than a band
            last = h - y0 <= 2 * band - 2 * margin
            y1 = h if last else y0 + band
            bands.append((y0, y1, last))
            if last:
                break
            y0 += band - 2 * margin
        _seg.update(total=sum(_patches(b - a, w, step, win_size) for a, b, _ in bands), done=0)
        masks = None
        for y0, y1, last in bands:
            out = inference(image_org[y0:y1], use_gpu_inference, batch_size, step_size, win_size)
            if masks is None:
                masks = [_np.zeros((h,) + m.shape[1:], dtype=m.dtype) for m in out]
            keep0 = 0 if y0 == 0 else margin
            keep1 = (y1 - y0) if last else (y1 - y0 - margin)
            for full, part in zip(masks, out):
                full[y0 + keep0 : y0 + keep1] = part[keep0:keep1]
        return tuple(masks)

    run._choirscan_banded = True  # type: ignore[attr-defined]
    return run


try:
    import homr.segmentation.inference_segnet as _segnet

    if not getattr(_segnet.inference, "_choirscan_banded", False):
        _segnet.inference = _banded(_segnet.inference)
    if not getattr(_segnet.Segnet.run, "_choirscan_counted", False):
        _segnet.Segnet.run = _counted(_segnet.Segnet.run)
except ImportError:  # homr not on the path (unit tests of other modules)
    pass

