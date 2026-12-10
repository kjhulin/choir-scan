"""A small stand-in for the `onnxruntime` Python package.

On the phone there is no onnxruntime wheel for Python, so homr's calls are
forwarded to ONNX Runtime for Android through a Java/Kotlin bridge object
(see OrtBridge.kt). Tensors that only move between model runs (the decoder's
key/value cache) stay on the Java side as integer handles, so only the
inputs and the outputs homr actually reads are copied.

The bridge must provide:
    open(path) -> int                         session id
    inputNames(sid) / outputNames(sid) -> [str]
    tensor(data: bytes, shape: long[], dtype: str) -> int   handle
    run(sid, names: [str], handles: int[], out_names: [str]) -> int[]
    data(handle) -> bytes, shape(handle) -> long[], dtype(handle) -> str
    release(handle)
"""

from __future__ import annotations

import os
import sys
import types
from typing import Any

import numpy as np

_bridge: Any = None
_models_dir: str | None = None

_DTYPES = {
    "float32": np.float32,
    "float16": np.float16,
    "int64": np.int64,
    "int32": np.int32,
    "uint8": np.uint8,
    "int8": np.int8,
    "bool": np.bool_,
    "float64": np.float64,
}


def install(bridge: Any, models_dir: str | None = None) -> None:
    """Registers this module as `onnxruntime` and connects it to the bridge."""
    global _bridge, _models_dir
    _bridge = bridge
    _models_dir = models_dir
    module = sys.modules[__name__]
    sys.modules["onnxruntime"] = module


def _resolve(path: str) -> str:
    if _models_dir:
        candidate = os.path.join(_models_dir, os.path.basename(path))
        if os.path.exists(candidate):
            return candidate
    return path


def _to_handle(array: Any) -> int:
    arr = np.ascontiguousarray(np.asarray(array))
    name = arr.dtype.name
    if name not in _DTYPES:
        raise TypeError(f"Unsupported dtype for the ONNX bridge: {name}")
    shape = [int(s) for s in arr.shape]
    return int(_bridge.tensor(arr.tobytes(), shape, name))


class OrtValue:
    def __init__(self, handle: int) -> None:
        self._handle = int(handle)

    @staticmethod
    def ortvalue_from_numpy(array: Any, device_type: str = "cpu", device_id: int = 0) -> "OrtValue":
        return OrtValue(_to_handle(array))

    def numpy(self) -> np.ndarray:
        dtype = _DTYPES[str(_bridge.dtype(self._handle))]
        shape = tuple(int(s) for s in _bridge.shape(self._handle))
        raw = bytes(_bridge.data(self._handle))
        return np.frombuffer(raw, dtype=dtype).reshape(shape).copy()

    def shape(self) -> list[int]:
        return [int(s) for s in _bridge.shape(self._handle)]

    def __del__(self) -> None:
        try:
            if _bridge is not None and self._handle >= 0:
                _bridge.release(self._handle)
                self._handle = -1
        except Exception:  # noqa: BLE001, S110
            pass


class _NodeArg:
    def __init__(self, name: str) -> None:
        self.name = name


class IOBinding:
    def __init__(self, session: "InferenceSession") -> None:
        self._session = session
        self._inputs: dict[str, OrtValue] = {}
        self._outputs: list[str] = []
        self._results: list[OrtValue] = []

    def bind_cpu_input(self, name: str, array: Any) -> None:
        self._inputs[name] = OrtValue(_to_handle(array))

    def bind_ortvalue_input(self, name: str, value: OrtValue) -> None:
        self._inputs[name] = value

    def bind_output(self, name: str, device_type: str = "cpu", device_id: int = 0, *a: Any, **k: Any) -> None:
        if name not in self._outputs:
            self._outputs.append(name)

    def clear_binding_inputs(self) -> None:
        self._inputs = {}

    def clear_binding_outputs(self) -> None:
        self._outputs = []

    def get_outputs(self) -> list[OrtValue]:
        return self._results

    def copy_outputs_to_cpu(self) -> list[np.ndarray]:
        return [v.numpy() for v in self._results]


class InferenceSession:
    def __init__(self, path: str, sess_options: Any = None, providers: Any = None, **kwargs: Any) -> None:
        resolved = _resolve(str(path))
        if not os.path.exists(resolved):
            raise FileNotFoundError(f"Model not found: {resolved}")
        self._sid = int(_bridge.open(resolved))
        self._inputs = [str(n) for n in _bridge.inputNames(self._sid)]
        self._outputs = [str(n) for n in _bridge.outputNames(self._sid)]

    def get_inputs(self) -> list[_NodeArg]:
        return [_NodeArg(n) for n in self._inputs]

    def get_outputs(self) -> list[_NodeArg]:
        return [_NodeArg(n) for n in self._outputs]

    def get_providers(self) -> list[str]:
        return ["CPUExecutionProvider"]

    def io_binding(self) -> IOBinding:
        return IOBinding(self)

    def _run_handles(self, names: list[str], values: list[OrtValue], out_names: list[str]) -> list[OrtValue]:
        handles = [v._handle for v in values]
        result = _bridge.run(self._sid, names, handles, out_names)
        return [OrtValue(int(h)) for h in result]

    def run_with_iobinding(self, iobinding: IOBinding, run_options: Any = None) -> None:
        names = list(iobinding._inputs.keys())
        values = [iobinding._inputs[n] for n in names]
        out_names = iobinding._outputs or self._outputs
        iobinding._results = self._run_handles(names, values, out_names)
        # Inputs bound from numpy are single use; cache values are owned by the caller.
        iobinding._inputs = {}

    def run(self, output_names: list[str] | None, input_feed: dict[str, Any], run_options: Any = None) -> list[np.ndarray]:
        names = list(input_feed.keys())
        values = [v if isinstance(v, OrtValue) else OrtValue(_to_handle(v)) for v in input_feed.values()]
        out_names = list(output_names) if output_names else self._outputs
        return [v.numpy() for v in self._run_handles(names, values, out_names)]


class SessionOptions:
    def __init__(self) -> None:
        self.graph_optimization_level = None
        self.intra_op_num_threads = 0
        self.inter_op_num_threads = 0


class GraphOptimizationLevel:
    ORT_DISABLE_ALL = 0
    ORT_ENABLE_BASIC = 1
    ORT_ENABLE_EXTENDED = 2
    ORT_ENABLE_ALL = 99


def get_available_providers() -> list[str]:
    return ["CPUExecutionProvider"]


def set_default_logger_severity(level: int) -> None:
    pass


def preload_dlls(*a: Any, **k: Any) -> None:
    pass


capi = types.SimpleNamespace()
