package com.cryptok.choirscanner.ml

import ai.onnxruntime.OnnxJavaType
import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.os.SystemClock
import android.util.Log
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicInteger

/**
 * Runs homr's ONNX models with ONNX Runtime for Android on behalf of the Python
 * code (choirscan/ort_bridge.py). Sessions and tensors are referred to by integer
 * handles so tensors that only flow between runs (the decoder cache) never get
 * copied into Python.
 */
object OrtBridge {
    private val env: OrtEnvironment = OrtEnvironment.getEnvironment()
    private val sessions = ConcurrentHashMap<Int, OrtSession>()
    private val sessionByPath = ConcurrentHashMap<String, Int>()
    private val pathOf = ConcurrentHashMap<Int, String>()
    /** Jobs that may use the models right now (see [hold]); sessions are only unloaded at 0. */
    private val users = AtomicInteger(0)
    private val tensors = ConcurrentHashMap<Int, OnnxTensor>()
    private val nextId = AtomicInteger(1)

    @JvmStatic
    fun open(path: String): Int {
        // homr creates a new session per image; reuse them, loading a model takes seconds.
        sessionByPath[path]?.let { return it }
        val id = nextId.getAndIncrement()
        sessions[id] = create(path)
        pathOf[id] = path
        sessionByPath[path] = id
        return id
    }

    private fun create(path: String): OrtSession {
        val options = OrtSession.SessionOptions().apply {
            setOptimizationLevel(OrtSession.SessionOptions.OptLevel.ALL_OPT)
            setIntraOpNumThreads(Runtime.getRuntime().availableProcessors().coerceIn(1, 4))
        }
        return env.createSession(path, options)
    }

    /** The session for [id], loaded again if [unloadIfIdle] freed it (ids stay valid). */
    private fun session(id: Int): OrtSession = sessions[id] ?: synchronized(this) {
        sessions[id] ?: create(pathOf.getValue(id)).also { sessions[id] = it }
    }

    /** A job that reads music starts; pair with [letGo]. */
    @JvmStatic
    fun hold() { users.incrementAndGet() }

    @JvmStatic
    fun letGo() { users.decrementAndGet() }

    /**
     * Frees the loaded models (several hundred MB of native memory) when no job uses them.
     * The next read loads them again, which takes a few seconds. Returns true if freed.
     */
    @JvmStatic
    fun unloadIfIdle(): Boolean = synchronized(this) {
        if (users.get() > 0 || sessions.isEmpty()) return false
        releaseAllTensors()
        sessions.keys.toList().forEach { id -> sessions.remove(id)?.close() }
        true
    }

    @JvmStatic
    fun inputNames(sessionId: Int): Array<String> = session(sessionId).inputNames.toTypedArray()

    @JvmStatic
    fun outputNames(sessionId: Int): Array<String> = session(sessionId).outputNames.toTypedArray()

    @JvmStatic
    fun tensor(data: ByteArray, shape: LongArray, dtype: String): Int {
        val buffer = ByteBuffer.allocateDirect(data.size).order(ByteOrder.nativeOrder())
        buffer.put(data)
        buffer.rewind()
        val tensor = when (dtype) {
            "float32" -> OnnxTensor.createTensor(env, buffer.asFloatBuffer(), shape)
            "float64" -> OnnxTensor.createTensor(env, buffer.asDoubleBuffer(), shape)
            "int64" -> OnnxTensor.createTensor(env, buffer.asLongBuffer(), shape)
            "int32" -> OnnxTensor.createTensor(env, buffer.asIntBuffer(), shape)
            "float16" -> OnnxTensor.createTensor(env, buffer, shape, OnnxJavaType.FLOAT16)
            "uint8" -> OnnxTensor.createTensor(env, buffer, shape, OnnxJavaType.UINT8)
            "int8" -> OnnxTensor.createTensor(env, buffer, shape, OnnxJavaType.INT8)
            "bool" -> OnnxTensor.createTensor(env, buffer, shape, OnnxJavaType.BOOL)
            else -> throw IllegalArgumentException("Unsupported dtype $dtype")
        }
        return store(tensor)
    }

    @JvmStatic
    fun run(sessionId: Int, names: Array<String>, handles: IntArray, outputNames: Array<String>): IntArray {
        val session = session(sessionId)
        val inputs = HashMap<String, OnnxTensor>(names.size)
        names.forEachIndexed { i, name -> inputs[name] = tensors.getValue(handles[i]) }
        // The Result is not closed on purpose: its tensors are handed out as handles
        // and closed one by one in release().
        val started = SystemClock.elapsedRealtime()
        val result = session.run(inputs, outputNames.toSet())
        val took = SystemClock.elapsedRealtime() - started
        // Only the slow runs (the staff finder's batches, the encoder), not every decoder step
        if (took >= 200) Log.i("ChoirScan", "ONNX ${pathOf[sessionId]?.substringAfterLast('/')} took $took ms")
        return IntArray(outputNames.size) { i ->
            val value = result.get(outputNames[i]).orElseThrow {
                IllegalStateException("Missing output ${outputNames[i]}")
            }
            store(value as OnnxTensor)
        }
    }

    @JvmStatic
    fun data(handle: Int): ByteArray {
        val buffer = tensors.getValue(handle).byteBuffer
        val bytes = ByteArray(buffer.remaining())
        buffer.get(bytes)
        return bytes
    }

    @JvmStatic
    fun shape(handle: Int): LongArray = tensors.getValue(handle).info.shape

    @JvmStatic
    fun dtype(handle: Int): String = when (tensors.getValue(handle).info.type) {
        OnnxJavaType.FLOAT -> "float32"
        OnnxJavaType.DOUBLE -> "float64"
        OnnxJavaType.INT64 -> "int64"
        OnnxJavaType.INT32 -> "int32"
        OnnxJavaType.FLOAT16 -> "float16"
        OnnxJavaType.UINT8 -> "uint8"
        OnnxJavaType.INT8 -> "int8"
        OnnxJavaType.BOOL -> "bool"
        else -> throw IllegalArgumentException("Unsupported tensor type")
    }

    @JvmStatic
    fun release(handle: Int) {
        tensors.remove(handle)?.close()
    }

    /** Frees every tensor still held, e.g. after a failed run. Sessions stay loaded. */
    @JvmStatic
    fun releaseAllTensors() {
        tensors.keys.toList().forEach { release(it) }
    }

    private fun store(tensor: OnnxTensor): Int {
        val id = nextId.getAndIncrement()
        tensors[id] = tensor
        return id
    }
}
