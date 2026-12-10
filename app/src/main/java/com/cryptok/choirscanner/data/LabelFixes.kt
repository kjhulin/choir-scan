package com.cryptok.choirscanner.data

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

/**
 * Staff-label fixes as test cases. When the user corrects who sings on a staff, the section keeps
 * both the app's first guess (staffmap.guess.json) and the fixed map (staffmap.json). [pack] puts
 * the image, its words and the fixed labels into one zip that, unpacked into a folder, is a case for
 * tests/test_private_scores.py, so each fix becomes a check that part detection gets it right.
 */
object LabelFixes {
    /** Format of expected.json in the zip, for the test runner. */
    const val VERSION = 1

    /** Staves whose labels the user changed from the app's guess; 0 without a guess. */
    fun changed(guess: StaffMap?, fixed: StaffMap?): Int {
        if (guess == null || fixed == null) return 0
        if (guess.systems.map { it.size } != fixed.systems.map { it.size }) {
            return fixed.labels.sumOf { it.size }
        }
        return guess.labels.zip(fixed.labels).sumOf { (g, f) ->
            g.zip(f).count { (a, b) -> a != b }
        }
    }

    fun changed(dir: File): Int = changed(SavedReading.guess(dir), SavedReading.map(dir))

    /** expected.json for the test runner: the fixed labels, and the guess for comparison. */
    fun expected(dir: File, guess: StaffMap?, fixed: StaffMap, pageFiles: List<String>): JSONObject {
        val o = JSONObject()
            .put("version", VERSION)
            .put("image", "crop.png")
            .put("words", "words.json")
            .put("labels", labelsJson(fixed.labels))
        guess?.let { o.put("guess", labelsJson(it.labels)) }
        val placements = SavedReading.pages(dir)
        if (placements != null && pageFiles.isNotEmpty()) {
            o.put(
                "placements",
                JSONArray(
                    placements.map {
                        JSONObject().put("file", it.file.name).put("left", it.at.left).put("top", it.at.top)
                            .put("scale", it.at.scale.toDouble())
                    },
                ),
            )
        }
        return o
    }

    /** Packs the section's fix into [outDir]/<title> staff fixes.zip. Throws if there is nothing to send. */
    fun pack(dir: File, outDir: File, title: String): File {
        val fixed = SavedReading.map(dir) ?: throw IllegalStateException("This section has no staff map")
        val crop = File(dir, "crop.png")
        if (!crop.exists()) throw IllegalStateException("The section's image is missing")
        val guess = SavedReading.guess(dir)
        val pages = SavedReading.pages(dir).orEmpty().map { it.file }
        val words = File(dir, "words.json")
        outDir.mkdirs()
        val name = title.replace(Regex("[^A-Za-z0-9 _-]"), "").trim().ifBlank { "section" }
        val out = File(outDir, "$name staff fixes.zip")
        ZipOutputStream(out.outputStream().buffered()).use { zip ->
            fun add(entry: String, bytes: ByteArray) {
                zip.putNextEntry(ZipEntry(entry))
                zip.write(bytes)
                zip.closeEntry()
            }
            add("crop.png", crop.readBytes())
            add("words.json", if (words.exists()) words.readBytes() else "[]".toByteArray())
            pages.forEach { add(it.name, it.readBytes()) }
            add("expected.json", expected(dir, guess, fixed, pages.map { it.name }).toString(1).toByteArray())
        }
        return out
    }

    private fun labelsJson(labels: List<List<List<String>>>) =
        JSONArray(labels.map { row -> JSONArray(row.map { JSONArray(it) }) })
}
