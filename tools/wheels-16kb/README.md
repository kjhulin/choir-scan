# 16 KB-aligned Python wheels

Google Play requires native code that loads on 16 KB memory-page devices. Chaquopy's
published Android builds of NumPy 1.26.2, OpenCV 4.5.1 and FreeType (used by Pillow) for
Python 3.10 are 4 KB aligned, so they would fail to load on those devices.

`.github/workflows/wheels-16kb.yml` rebuilds the same versions with Chaquopy's own
`build-wheel.py` (tag 17.2.0, which links with `-z max-page-size=16384`) for arm64-v8a,
checks them with `tests/check_16kb.py --strict`, and commits them to `third_party/wheels/`.
They carry build number 16, higher than Chaquopy's, so pip prefers them when
`app/build.gradle.kts` adds that folder with `--find-links`.

Re-run the workflow (Actions tab, "Build 16 KB Python wheels", Run workflow) if the
Python target or package versions change.
