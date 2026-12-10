package com.cryptok.choirscanner.ml

import android.content.Context
import com.chaquo.python.Python
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import java.io.File
import java.util.zip.ZipInputStream

/**
 * Downloads homr's models once (about 175 MB) into the app's private storage: from our mirror
 * release first, then homr's own (see choirscan/model_files.py), each zip checked against its
 * SHA-256. A dropped connection resumes where it stopped, also after the app was closed.
 */
class ModelManager(private val context: Context) {
    data class Model(val file: String, val urls: List<String>, val sha256: String, val size: Long)

    val modelsDir: File = File(context.filesDir, "models").apply { mkdirs() }

    /** Unfinished zips; kept in files (not cache) so the system doesn't clear them mid-way. */
    private val partialDir: File = File(modelsDir, "download")

    private var running: Downloader? = null

    fun required(): List<Model> {
        val app = Python.getInstance().getModule("choirscan.app")
        app.callAttr("setup", modelsDir.absolutePath, OrtBridge)
        val json = app.callAttr("required_models_json").toString()
        val arr = JSONArray(json)
        return (0 until arr.length()).map {
            val o = arr.getJSONObject(it)
            val urls = o.optJSONArray("urls")?.let { a -> (0 until a.length()).map { i -> a.getString(i) } }
                ?: listOf(o.getString("url"))
            Model(o.getString("file"), urls, o.optString("sha256"), o.optLong("size"))
        }
    }

    fun missing(): List<Model> = required().filter { !File(modelsDir, it.file).exists() }

    /** Bytes still to download (0 if unknown), for the mobile-data question. */
    fun missingBytes(todo: List<Model> = missing()): Long = todo.sumOf { m ->
        val part = File(partialDir, zipName(m) + ".part")
        (m.size - if (part.exists()) part.length() else 0L).coerceAtLeast(0)
    }

    /** Stops a download in progress; what arrived is kept and resumed next time. */
    fun cancel() { running?.cancelled = true }

    /** progress(fileIndex, fileCount, bytesDone, bytesTotal), bytes over all the files. */
    suspend fun download(progress: (Int, Int, Long, Long) -> Unit) = withContext(Dispatchers.IO) {
        val todo = missing()
        val total = todo.sumOf { it.size }
        var before = 0L
        partialDir.mkdirs()  // also recreates modelsDir if it was removed while the app ran
        val downloader = Downloader().also { running = it }
        try {
            todo.forEachIndexed { index, model ->
                val zip = File(partialDir, zipName(model))
                downloader.fetch(model.urls, zip, model.sha256, model.size) { done, size ->
                    if (total > 0) progress(index, todo.size, before + done, total)
                    else progress(index, todo.size, done, size)
                }
                before += model.size
                unzip(zip, modelsDir)
                zip.delete()
                if (!File(modelsDir, model.file).exists()) error("${model.file} was not in the download")
            }
        } finally {
            running = null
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

    private fun zipName(m: Model) = m.urls.first().substringAfterLast('/')

    private fun unzip(zip: File, dest: File) {
        dest.mkdirs()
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
