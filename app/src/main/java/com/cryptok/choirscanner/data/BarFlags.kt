package com.cryptok.choirscanner.data

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

/**
 * Bars where none of the offered readings was right, as test cases for the reader. [pack] zips the
 * section's image (and its pages), the reading (full.musicxml, positions.json, candidates.json) and
 * flags.json, which lists each flagged bar with its place on crop.png and the readings that were
 * offered. Whoever gets the zip writes the right notes for those bars into an answer key.
 */
object BarFlags {
    const val VERSION = 1

    private val FILES = listOf(
        "crop.png", "full.musicxml", "practice.musicxml", "positions.json", "candidates.json", "checks.json",
        "words.json", "staffmap.json", "pages.json", "meta.json",
    )

    /** flags.json: every bar the user flagged, with the candidate entry it came from. */
    fun flags(dir: File, startBar: Int): JSONObject {
        val checks = JSONObject(File(dir, "checks.json").readText()).getJSONArray("bars")
        val candidates = File(dir, "candidates.json").takeIf { it.exists() }?.readText()
            ?.let { JSONObject(it).optJSONArray("bars") } ?: JSONArray()
        val byKey = (0 until candidates.length()).associate { i ->
            val c = candidates.getJSONObject(i)
            "${c.getString("part")}:${c.getInt("measure")}" to c
        }
        val out = JSONArray()
        for (i in 0 until checks.length()) {
            val c = checks.getJSONObject(i)
            if (c.getInt("pick") >= 0) continue
            val part = c.getString("part")
            val measure = c.getInt("measure")
            val entry = JSONObject()
                .put("part", part)
                .put("measure", measure)
                .put("sectionBar", measure - startBar + 1)
            byKey["$part:$measure"]?.let { cand ->
                cand.optJSONObject("box")?.let { entry.put("box", it) }
                val readings = cand.optJSONArray("readings") ?: JSONArray()
                entry.put("offered", JSONArray((0 until readings.length()).map { readings.getJSONObject(it).optString("label") }))
            }
            out.put(entry)
        }
        return JSONObject().put("version", VERSION).put("image", "crop.png").put("bars", out)
    }

    /** Packs the flagged bars into [outDir]/<title> bars to fix.zip. Throws if there is nothing to send. */
    fun pack(dir: File, outDir: File, title: String, startBar: Int): File {
        val flags = flags(dir, startBar)
        if (flags.getJSONArray("bars").length() == 0) throw IllegalStateException("No bars are flagged")
        if (!File(dir, "crop.png").exists()) throw IllegalStateException("The section's image is missing")
        val pages = SavedReading.pages(dir).orEmpty().map { it.file }
        outDir.mkdirs()
        val name = title.replace(Regex("[^A-Za-z0-9 _-]"), "").trim().ifBlank { "section" }
        val out = File(outDir, "$name bars to fix.zip")
        ZipOutputStream(out.outputStream().buffered()).use { zip ->
            fun add(entry: String, bytes: ByteArray) {
                zip.putNextEntry(ZipEntry(entry))
                zip.write(bytes)
                zip.closeEntry()
            }
            for (f in FILES) File(dir, f).takeIf { it.exists() }?.let { add(f, it.readBytes()) }
            pages.filter { it.exists() }.forEach { add(it.name, it.readBytes()) }
            add("flags.json", flags.toString(1).toByteArray())
        }
        return out
    }
}
