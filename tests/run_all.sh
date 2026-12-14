#!/usr/bin/env bash
# Runs every recognition test, as the "Recognition tests" workflow does, on this machine.
# Used by Claude cloud sessions before opening a pull request that touches
# app/src/main/python/** or tests/** (CI runs these only on demand, to save Actions minutes).
#
#   bash tests/run_all.sh            # creates .venv-tests with the pinned packages if needed
#
# Model outputs are reused from ~/.cache/choirscan-infer (see tests/infer_cache.py);
# CHOIRSCAN_INFER_CACHE_OFF=1 runs every network call.
set -u
cd "$(dirname "$0")/.."
PY=${PYTHON:-.venv-tests/bin/python}
if [ ! -x "$PY" ]; then
  uv venv -q -p 3.10 .venv-tests
  VIRTUAL_ENV=.venv-tests uv pip install -q numpy==1.26.2 opencv-python-headless==4.5.5.64 \
    pillow==11.0.0 typing_extensions onnxruntime music21
fi
export PYTHONUNBUFFERED=1 CHOIRSCAN_INFER_CACHE=${CHOIRSCAN_INFER_CACHE:-~/.cache/choirscan-infer}
M=~/.cache/choirscan-models
failed=()
run() { echo "== $*"; "$PY" "$@" || failed+=("$1"); }
for t in lyrics tempo voices rhythm staffmap bar_count triplets candidates readings keys clefs meter multirest; do run -I tests/test_${t}_units.py; done
run -I tests/test_staff_start.py
run -I tests/test_no_onnxruntime.py
for t in run_tests test_staff_changes test_cue_notes test_keyboard test_old_opencv test_multipage test_corpus scoreboard; do
  run tests/$t.py --models $M
done
if [ ${#failed[@]} -gt 0 ]; then echo "FAILED: ${failed[*]}"; exit 1; fi
echo "ALL RECOGNITION TESTS PASSED"
