# homr (vendored)

`app/src/main/python/homr/` is a copy of the `homr/` package of
[homr](https://github.com/liebharc/homr) at commit `69335ba` on `main` (December 2026,
after v0.7.1) by Christian Liebhardt and contributors, licensed under AGPL-3.0 (`LICENSE`)
with the homr app permission (`LICENSE_EXCEPTION.md`). The model weights (CC BY-SA 4.0,
`LICENSE_WEIGHTS.md`) are downloaded by the app on first use from homr's GitHub releases;
see `LICENSE_FAQ.md` for their training data.

Choir Scan's changes inside the package are marked with `choirscan:` comments:

- `transformer/decoder_inference.py`: each symbol's confidence, and the top 3 guesses for
  unsure notes (the "Check bars" choices)
- `transformer/vocabulary.py`: keeps a repeated time signature that follows music
- `music_xml/`: `homr-position`/`homr-conf` note attributes while choirscan works on the
  score (`writer.KEEP_MODEL_ATTRIBUTES`), `guessed="yes"`/`read="yes"` on time signatures,
  no empty first bar at a system's opening barline
- `number_recognition.py`: multi-rest counts per staff off (`READ_MULTIRESTS`);
  `choirscan/multirest.py` counts them across the system

Other changes needed to run on Android live outside the package, in
`app/src/main/python/choirscan/compat.py` (shims for Python 3.10, numpy 1.26 and
OpenCV 4.5) and `choirscan/ort_bridge.py` (routes `onnxruntime` calls to ONNX Runtime
for Android). To update homr: copy the newer `homr/` over the folder, re-apply the changes
above (`git diff` against the previous vendored commit shows them), and run
`tests/run_all.sh` and `tests/scoreboard.py --private`.
