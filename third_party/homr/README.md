# homr (vendored)

`app/src/main/python/homr/` is an unmodified copy of [homr](https://github.com/liebharc/homr)
v0.7.1 (tag `v0.7.1`) by Christian Liebhardt and contributors, licensed under
AGPL-3.0 (`LICENSE`). The model weights are downloaded by the app on first use from
homr's GitHub releases; see `LICENSE_FAQ.md` for what is known about their licence.

Changes needed to run on Android live outside the package, in
`app/src/main/python/choirscan/compat.py` (shims for Python 3.10, numpy 1.26 and
OpenCV 4.5) and `choirscan/ort_bridge.py` (routes `onnxruntime` calls to ONNX Runtime
for Android). To update homr, replace the folder with a newer tag and re-run the tests in `tests/`.
