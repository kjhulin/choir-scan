"""Desktop stand-in for OrtBridge.kt, backed by the real onnxruntime wheel, to test ort_bridge.py."""
import numpy as np
import onnxruntime as real

class FakeBridge:
    def __init__(self):
        self.sessions = {}; self.tensors = {}; self.next = 1; self.copies = 0
    def open(self, path):
        sid = self.next; self.next += 1
        self.sessions[sid] = real.InferenceSession(path, providers=["CPUExecutionProvider"]); return sid
    def inputNames(self, sid): return [i.name for i in self.sessions[sid].get_inputs()]
    def outputNames(self, sid): return [o.name for o in self.sessions[sid].get_outputs()]
    def tensor(self, data, shape, dtype):
        h = self.next; self.next += 1
        self.tensors[h] = np.frombuffer(bytes(data), dtype=dtype).reshape(shape).copy(); return h
    def run(self, sid, names, handles, out_names):
        feed = {n: self.tensors[h] for n, h in zip(names, handles)}
        outs = self.sessions[sid].run(list(out_names), feed)
        res = []
        for o in outs:
            h = self.next; self.next += 1; self.tensors[h] = np.ascontiguousarray(o); res.append(h)
        return res
    def data(self, h): self.copies += 1; return self.tensors[h].tobytes()
    def shape(self, h): return list(self.tensors[h].shape)
    def dtype(self, h): return self.tensors[h].dtype.name
    def release(self, h): self.tensors.pop(h, None)


def _cache_after_setup():
    """With CHOIRSCAN_INFER_CACHE set, app.setup() also turns on tests/infer_cache.py."""
    import os
    if not os.environ.get("CHOIRSCAN_INFER_CACHE"):
        return
    from choirscan import app
    setup = app.setup
    def setup_and_cache(models_dir, bridge=None):
        setup(models_dir, bridge)
        import infer_cache
        infer_cache.install(models_dir)
    app.setup = setup_and_cache

_cache_after_setup()
