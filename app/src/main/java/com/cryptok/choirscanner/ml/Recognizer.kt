package com.cryptok.choirscanner.ml

import android.graphics.Bitmap
import com.cryptok.choirscanner.data.Images
import com.cryptok.choirscanner.data.SavedReading
import com.cryptok.choirscanner.data.StaffMap
import com.chaquo.python.Python
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.latin.TextRecognizerOptions
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.tasks.await
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import kotlin.math.roundToInt

/** Called from Python with progress updates. */
class ProgressSink(
    private val onUpdate: (String, Double) -> Unit,
    private val onPage: ((Int, PageProgress) -> Unit)? = null,
) {
    fun update(stage: String, fraction: Double) = onUpdate(stage, fraction)

    /** What Python is doing on page [index] of the section (see choirscan/app.py _view). */
    fun page(index: Int, json: String) {
        val cb = onPage ?: return
        runCatching { PageProgress.parse(json) }.getOrNull()?.let { cb(index, it) }
    }
}

/**
 * A page of the section while it's read: the staves found on it (in the page image's
 * pixels, [left, top, right, bottom] per staff, per system), whether staves are being looked
 * for ([working]), whether it has no music ([skipped]), and the staff being read ([active]:
 * system and staff on this page).
 */
data class PageProgress(
    val systems: List<List<FloatArray>>,
    val working: Boolean,
    val skipped: Boolean,
    val active: Pair<Int, Int>?,
) {
    companion object {
        fun parse(json: String): PageProgress {
            val o = JSONObject(json)
            val sys = o.getJSONArray("systems")
            val systems = (0 until sys.length()).map { i ->
                val row = sys.getJSONArray(i)
                (0 until row.length()).map { j ->
                    val b = row.getJSONArray(j)
                    FloatArray(4) { k -> b.getDouble(k).toFloat() }
                }
            }
            val a = o.optJSONArray("active")
            val active = if (a != null && a.length() == 2) a.getInt(0) to a.getInt(1) else null
            return PageProgress(systems, o.optBoolean("working"), o.optBoolean("skipped"), active)
        }
    }
}

/** A page of a section joined from several: its own image, and where it went in the joined one. */
data class PagePiece(val file: File, val at: Placement)

data class VoiceSummary(val id: String, val name: String, val notes: Int, val lyrics: Int, val code: String = "")

/**
 * A staff whose notes don't fit its label (a "Soprano" staff sitting low in the treble clef):
 * [suggest] is the label that fits. Lines and systems are as on the staff map.
 */
data class LabelCheck(val system: Int, val line: Int, val label: List<String>, val suggest: List<String>)

data class RecognitionResult(
    val musicXml: File,
    val measures: Int,
    val voices: List<VoiceSummary>,
    val lyricsPlaced: Int,
    val warnings: List<String>,
    val labelChecks: List<LabelCheck> = emptyList(),
    /** The printed number of the first bar read: 0 for a pickup, or from bar numbers on the page. */
    val firstBar: Int = 1,
)

class Recognizer(private val models: ModelManager) {

    /** Words (ML Kit "elements") with their boxes, in the bitmap's pixels, as JSON for Python. */
    suspend fun readWords(bitmap: Bitmap): String = wordsArray(bitmap, null).toString()

    /**
     * Words of a section joined from several pages, read page by page (ML Kit reads small
     * text better on a page than on one very tall image) and moved to where each page went
     * in the joined image.
     */
    suspend fun readWords(pieces: List<File>, placed: List<Placement>): String {
        val all = JSONArray()
        for ((file, at) in pieces.zip(placed)) {
            val bmp = withContext(Dispatchers.IO) { Images.loadFile(file) } ?: continue
            try {
                val words = wordsArray(bmp, at)
                for (i in 0 until words.length()) all.put(words.get(i))
            } finally {
                bmp.recycle()
            }
        }
        return all.toString()
    }

    private suspend fun wordsArray(bitmap: Bitmap, at: Placement?): JSONArray {
        val client = TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS)
        try {
            val text = client.process(InputImage.fromBitmap(bitmap, 0)).await()
            val arr = JSONArray()
            for (block in text.textBlocks) for (line in block.lines) for (el in line.elements) {
                val box = el.boundingBox ?: continue
                fun x(v: Int) = at?.x(v) ?: v
                fun y(v: Int) = at?.y(v) ?: v
                arr.put(
                    JSONObject()
                        .put("text", el.text)
                        .put("left", x(box.left)).put("top", y(box.top))
                        .put("right", x(box.right)).put("bottom", y(box.bottom)),
                )
            }
            return arr
        } finally {
            client.close()
        }
    }

    /**
     * Joins the highlighted pieces of a section that runs over several pages into one image,
     * [out] (see choirscan/stitch.py). Returns where each piece went.
     */
    suspend fun stitch(pieces: List<File>, out: File): List<Placement> = withContext(Dispatchers.Default) {
        val json = Python.getInstance().getModule("choirscan.app")
            .callAttr("stitch", JSONArray(pieces.map { it.absolutePath }).toString(), out.absolutePath).toString()
        val o = JSONObject(json)
        if (!o.getBoolean("ok")) throw RecognitionException(o.optString("error"), o.optString("trace"))
        val a = o.getJSONArray("pieces")
        (0 until a.length()).map { i ->
            val p = a.getJSONObject(i)
            Placement(p.getInt("left"), p.getInt("top"), p.getDouble("scale").toFloat())
        }
    }

    /**
     * Finds the systems and staves on [image] (fast, no notes yet) and guesses who sings on
     * each: from part names printed at the start of the staves where there are any, else
     * preferring [preferred] (the last layout used) where a system has that many staves.
     * [text] is the OCR words of [image] (see [readWords]).
     */
    suspend fun detect(
        image: File,
        text: String,
        preferred: List<List<String>>,
        pages: List<PagePiece>?,
        onPage: ((Int, PageProgress) -> Unit)?,
        progress: (String, Double) -> Unit,
    ): StaffMap {
        return withContext(Dispatchers.Default) {
            val layout = withPages(JSONObject().put("staves", nested(preferred)), pages).toString()
            val app = Python.getInstance().getModule("choirscan.app")
            app.callAttr("setup", models.modelsDir.absolutePath, OrtBridge)
            val json = try {
                app.callAttr("detect", image.absolutePath, layout, text, ProgressSink(progress, onPage)).toString()
            } finally {
                OrtBridge.releaseAllTensors()
            }
            val o = JSONObject(json)
            if (!o.getBoolean("ok")) throw RecognitionException(o.optString("error"), o.optString("trace"))
            SavedReading.parseMap(o)
        }
    }

    private fun nested(staves: List<List<String>>) = JSONArray(staves.map { JSONArray(it) })

    /** For a section joined from several pages, Python reads each page on its own (much faster). */
    private fun withPages(layout: JSONObject, pages: List<PagePiece>?): JSONObject {
        if (pages.isNullOrEmpty()) return layout
        return layout.put(
            "pages",
            JSONArray(
                pages.map {
                    JSONObject().put("path", it.file.absolutePath).put("left", it.at.left)
                        .put("top", it.at.top).put("scale", it.at.scale.toDouble())
                },
            ),
        )
    }

    /**
     * Runs OCR and then homr (in Python) on [image], a PNG of the highlighted section.
     * [map] says who sings on every staff of every system; it must come from [detect] on the same image.
     * [words] is the OCR words of [image] (see [readWords]).
     */
    suspend fun recognize(
        image: File,
        words: String,
        map: StaffMap,
        outDir: File,
        pages: List<PagePiece>?,
        onPage: ((Int, PageProgress) -> Unit)?,
        progress: (String, Double) -> Unit,
    ): RecognitionResult {
        return withContext(Dispatchers.Default) {
            val layout = withPages(JSONObject().put("systems", JSONArray(map.labels.map { nested(it) })), pages).toString()
            val app = Python.getInstance().getModule("choirscan.app")
            app.callAttr("setup", models.modelsDir.absolutePath, OrtBridge)
            val json = try {
                app.callAttr(
                    "recognize", image.absolutePath, layout, words, outDir.absolutePath,
                    ProgressSink(progress, onPage),
                ).toString()
            } finally {
                OrtBridge.releaseAllTensors()
            }
            val o = JSONObject(json)
            if (!o.getBoolean("ok")) {
                throw RecognitionException(o.optString("error"), o.optString("trace"))
            }
            parse(o)
        }
    }

    /** Writes the practice score: [count] bars starting at bar [start] (0-based). */
    fun trim(full: File, start: Int, count: Int, out: File): List<VoiceSummary> {
        val json = Python.getInstance().getModule("choirscan.app")
            .callAttr("trim", full.absolutePath, start, count, out.absolutePath).toString()
        return voices(JSONObject(json).getJSONArray("voices"))
    }

    private fun parse(o: JSONObject): RecognitionResult {
        val warnings = o.getJSONArray("warnings").let { a -> (0 until a.length()).map { a.getString(it) } }
        return RecognitionResult(
            musicXml = File(o.getString("path")),
            measures = o.getInt("measures"),
            voices = voices(o.getJSONArray("voices")),
            lyricsPlaced = o.getInt("lyricsPlaced"),
            warnings = warnings,
            labelChecks = labelChecks(o.optJSONArray("labelChecks")),
            firstBar = o.optInt("firstBar", 1),
        )
    }

    private fun labelChecks(a: JSONArray?): List<LabelCheck> = (0 until (a?.length() ?: 0)).mapNotNull {
        val c = a!!.getJSONObject(it)
        fun codes(name: String) = c.getJSONArray(name).let { x -> (0 until x.length()).map { i -> x.getString(i) } }
        runCatching { LabelCheck(c.getInt("system"), c.getInt("line"), codes("label"), codes("suggest")) }.getOrNull()
    }

    private fun voices(a: JSONArray) = (0 until a.length()).map {
        val v = a.getJSONObject(it)
        VoiceSummary(v.getString("id"), v.getString("name"), v.getInt("notes"), v.getInt("lyrics"), v.optString("code"))
    }
}

/** Where a piece of a joined section went: a point (x, y) of the piece lands at (x * scale + left, y * scale + top). */
data class Placement(val left: Int, val top: Int, val scale: Float) {
    fun x(v: Int) = (v * scale).roundToInt() + left
    fun y(v: Int) = (v * scale).roundToInt() + top
}

class RecognitionException(message: String, val trace: String) : Exception(message)
