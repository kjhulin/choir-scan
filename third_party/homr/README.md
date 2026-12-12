# homr (vendored)

`app/src/main/python/homr/` is a copy of [homr](https://github.com/liebharc/homr)
v0.7.1 (tag `v0.7.1`) by Christian Liebhardt and contributors, licensed under
AGPL-3.0 (`LICENSE`). The model weights are downloaded by the app on first use from
homr's GitHub releases; see `LICENSE_FAQ.md` for what is known about their licence.

Changes needed to run on Android live outside the package, in
`app/src/main/python/choirscan/compat.py` (shims for Python 3.10, numpy 1.26 and
OpenCV 4.5) and `choirscan/ort_bridge.py` (routes `onnxruntime` calls to ONNX Runtime
for Android). To update homr, replace the folder with a newer tag and re-run the tests in `tests/`.

The only in-package changes (marked `choirscan:`) are speed-only backports from homr main,
which give the same results: `TouchFilter` and the union-find `merge_overlaying_bounding_boxes`
in `bounding_boxes.py`, and in `staff_detection.py` the set-based `StaffLineSegment.merge`,
`_StaffDraft`, the `TouchFilter` search in `find_staff_anchors` and the vectorised row count in
`find_horizontal_lines`. homr main already has them, so an upgrade to main drops nothing.
