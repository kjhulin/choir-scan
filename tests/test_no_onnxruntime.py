"""Simulates the phone, where no onnxruntime package exists: importing the app and
listing the models must work before and after the bridge is connected."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "src", "main", "python"))

class _Block:
    def find_spec(self, name, path=None, target=None):
        if name == "onnxruntime" or name.startswith("onnxruntime."):
            raise ImportError("no onnxruntime on the phone")
        return None

sys.meta_path.insert(0, _Block())
from choirscan import app  # noqa: E402
models = json.loads(app.required_models_json())
assert len(models) == 4 and all(m["url"].endswith(".zip") for m in models), models
# Every model is in model_files.ZIPS, so the app checks its checksum and tries our mirror first
assert all(len(m["sha256"]) == 64 and m["size"] > 0 and "kjhulin/choir-scan" in m["urls"][0] for m in models), models

class _NoBridge:
    def __getattr__(self, name):
        raise AssertionError(f"bridge.{name} called during setup")

app.setup("/tmp/models", _NoBridge())
import homr.segmentation.inference_segnet as seg  # noqa: E402
assert seg.segnet_path_onnx.startswith("/tmp/models/"), seg.segnet_path_onnx
import homr.number_recognition as numbers  # noqa: E402
assert numbers.model_path.startswith("/tmp/models/"), numbers.model_path
assert sys.modules["onnxruntime"].__name__ == "choirscan.ort_bridge"
print("PASS: works without onnxruntime")
