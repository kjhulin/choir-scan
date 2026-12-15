package com.cryptok.choirscanner.ml

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.os.Bundle
import android.os.SystemClock
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import java.nio.FloatBuffer
import org.junit.Test
import org.junit.runner.RunWith

/**
 * Times the staff-finder model (segnet) on the phone with different ONNX Runtime settings.
 * Uses the models the app already downloaded. Install only the test APK and run:
 *   adb shell am instrument -w -e class com.cryptok.choirscanner.ml.SegnetBenchmark \
 *       com.cryptok.choirscanner.test/androidx.test.runner.AndroidJUnitRunner
 * Results: logcat tag SegnetBench (and the instrument output).
 */
@RunWith(AndroidJUnit4::class)
class SegnetBenchmark {
    private val env = OrtEnvironment.getEnvironment()

    private fun log(line: String) {
        Log.i("SegnetBench", line)
        InstrumentationRegistry.getInstrumentation().sendStatus(0, Bundle().apply { putString("stream", line + "\n") })
    }

    @Test
    fun segnetSettings() {
        val dir = File(InstrumentationRegistry.getInstrumentation().targetContext.filesDir, "models")
        val models = dir.listFiles { f -> f.name.startsWith("segnet_") && f.name.endsWith(".onnx") }.orEmpty()
        log("cores=${Runtime.getRuntime().availableProcessors()} models=${models.map { it.name }}")
        val fp32 = models.firstOrNull { !it.name.contains("fp16") } ?: error("segnet not downloaded")
        val batch = 8
        val shape = longArrayOf(batch.toLong(), 3, 320, 320)
        val data = FloatArray(batch * 3 * 320 * 320) { i -> if ((i / 7) % 11 == 0) 0f else 255f }

        fun opts(threads: Int, spin: Boolean = true) = OrtSession.SessionOptions().apply {
            setOptimizationLevel(OrtSession.SessionOptions.OptLevel.ALL_OPT)
            setIntraOpNumThreads(threads)
            if (!spin) addConfigEntry("session.intra_op.allow_spinning", "0")
        }

        val all = listOf<Pair<String, () -> OrtSession.SessionOptions>>(
            "cpu 4 threads (current)" to { opts(4) },
            "cpu 4 threads, no spin" to { opts(4, spin = false) },
            "cpu 3 threads" to { opts(3) },
            "cpu 5 threads" to { opts(5) },
            "xnnpack 4 threads" to { opts(1).apply { addXnnpack(mapOf("intra_op_num_threads" to "4")) } },
            "xnnpack 5 threads" to { opts(1).apply { addXnnpack(mapOf("intra_op_num_threads" to "5")) } },
        )
        // A hot phone slows down a lot, so: pause between settings (-e pause seconds) and run
        // the list twice, the second time in reverse order
        val args = InstrumentationRegistry.getArguments()
        val pauseMs = (args.getString("pause") ?: "60").toLong() * 1000
        val configs = all + all.reversed()
        val power = InstrumentationRegistry.getInstrumentation().targetContext
            .getSystemService(android.content.Context.POWER_SERVICE) as android.os.PowerManager
        fun thermal() = if (android.os.Build.VERSION.SDK_INT >= 29) power.currentThermalStatus else -1
        for ((name, make) in configs) {
            try {
                val t0 = SystemClock.elapsedRealtime()
                env.createSession(fp32.path, make()).use { session ->
                    val load = SystemClock.elapsedRealtime() - t0
                    val times = mutableListOf<Long>()
                    repeat(4) {
                        OnnxTensor.createTensor(env, FloatBuffer.wrap(data), shape).use { input ->
                            val s = SystemClock.elapsedRealtime()
                            session.run(mapOf(session.inputNames.first() to input)).close()
                            times += SystemClock.elapsedRealtime() - s
                        }
                    }
                    val runs = times.drop(1).sorted()
                    log("[thermal ${thermal()}] $name: load ${load} ms, first ${times[0]} ms, batch of $batch median ${runs[1]} ms (min ${runs[0]}, max ${runs[2]})")
                }
            } catch (e: Throwable) {
                log("$name: failed ${e.javaClass.simpleName}: ${e.message?.take(200)}")
            }
            SystemClock.sleep(pauseMs)
        }
    }
}
