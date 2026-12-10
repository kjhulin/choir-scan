package com.cryptok.choirscanner.ml

import android.content.Context
import com.chaquo.python.Python
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.zip.ZipInputStream

/** Downloads homr's models once (about 175 MB) into the app's private storage. */
class ModelManager(private val context: Context) {
    data class Model(val file: String, val url: String)

    val modelsDir: File = File(context.filesDir, "models").apply { mkdirs() }

    fun required(): List<Model> {
        val app = Python.getInstance().getModule("choirscan.app")
        app.callAttr("setup", modelsDir.absolutePath, OrtBridge)
        val json = app.callAttr("required_models_json").toString()
        val arr = JSONArray(json)
        return (0 until arr.length()).map {
            val o = arr.getJSONObject(it)
            Model(o.getString("file"), o.getString("url"))
        }
    }

    fun missing(): List<Model> = required().filter { !File(modelsDir, it.file).exists() }

    /** progress(fileIndex, fileCount, bytesDone, bytesTotal) */
    suspend fun download(progress: (Int, Int, Long, Long) -> Unit) = withContext(Dispatchers.IO) {
        val todo = missing()
        todo.forEachIndexed { index, model ->
            val zip = File(context.cacheDir, model.file + ".zip")
            val conn = (URL(model.url).openConnection() as HttpURLConnection).apply {
                instanceFollowRedirects = true
                connectTimeout = 30_000
                readTimeout = 60_000
            }
            try {
                if (conn.responseCode !in 200..299) error("Download failed (${conn.responseCode}) for ${model.url}")
                val total = conn.contentLengthLong
                conn.inputStream.use { input ->
                    zip.outputStream().use { out ->
                        val buf = ByteArray(1 shl 16)
                        var done = 0L
                        var last = 0L
                        while (true) {
                            val n = input.read(buf)
                            if (n < 0) break
                            out.write(buf, 0, n)
                            done += n
                            if (done - last > 512 * 1024) {
                                progress(index, todo.size, done, total)
                                last = done
                            }
                        }
                        progress(index, todo.size, done, total)
                    }
                }
            } finally {
                conn.disconnect()
            }
            unzip(zip, modelsDir)
            zip.delete()
            if (!File(modelsDir, model.file).exists()) error("${model.file} was not in the download")
        }
        removeOld()
    }

    /** Models of an older homr that the current one doesn't use (about 100 MB after an upgrade). */
    private fun removeOld() {
        val keep = required().map { it.file }.toSet()
        modelsDir.listFiles()?.forEach { f ->
            if (f.name.endsWith(".onnx") && f.name !in keep) f.delete()
        }
    }

    private fun unzip(zip: File, dest: File) {
        ZipInputStream(zip.inputStream().buffered()).use { zin ->
            while (true) {
                val entry = zin.nextEntry ?: break
                val name = File(entry.name).name
                if (!entry.isDirectory && name.endsWith(".onnx")) {
                    val tmp = File(dest, "$name.part")
                    tmp.outputStream().use { zin.copyTo(it) }
                    tmp.renameTo(File(dest, name))
                }
            }
        }
    }
}
