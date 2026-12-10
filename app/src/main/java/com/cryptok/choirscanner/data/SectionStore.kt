package com.cryptok.choirscanner.data

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.UUID

/**
 * A highlighted section of music saved on the phone. Files live in
 * filesDir/sections/<id>/: crop.png (the highlighted image), full.musicxml (every bar
 * recognized, one part per voice), practice.musicxml (the chosen bars) and meta.json.
 * A section highlighted over several pages has them joined, one under another, in crop.png.
 * The step-3 player reads practice.musicxml.
 */
data class Section(
    val id: String,
    val title: String,
    val created: Long,
    val layoutLabel: String,
    val staves: List<List<String>>,
    val myPart: String?,
    val totalBars: Int,
    val startBar: Int,
    val barCount: Int,
    val dir: File,
    /** Pages (or photos) the section was highlighted on; crop.png has them one under another. */
    val pages: Int = 1,
    /** Opened from a .choirscan file someone shared, and no part chosen yet: the player asks which one. */
    val askPart: Boolean = false,
    /** Came from a .choirscan file rather than a scan on this phone. */
    val imported: Boolean = false,
    /** Ties copies of a shared section together (see [SectionBundle]); null for one never shared. */
    val shareId: String? = null,
    /** The song's name, read from the score or its file name when it was scanned (see [SongTitle]). */
    val song: String? = null,
    /** The printed number of the reading's first bar (0 for a pickup); sections saved before this knew none. */
    val firstBar: Int = 1,
) {
    /** The score's own number for bar [i] of the section (0 = its first bar). */
    fun barNumber(i: Int): Int = firstBar + startBar + i

    val crop get() = File(dir, "crop.png")
    val fullXml get() = File(dir, "full.musicxml")
    val practiceXml get() = File(dir, "practice.musicxml")
    /** Where each note of full.musicxml sits on crop.png (see choirscan/positions.py). */
    val positions get() = File(dir, "positions.json")
}

class SectionStore(context: Context) {
    private val root = File(context.filesDir, "sections").apply { mkdirs() }
    private val cacheDir = context.cacheDir

    fun newDir(): File = File(root, UUID.randomUUID().toString()).apply { mkdirs() }

    fun list(): List<Section> = root.listFiles().orEmpty()
        .filter { !it.name.startsWith(".") } // half-unpacked shared files
        .mapNotNull { load(it) }
        .sortedByDescending { it.created }

    fun load(dir: File): Section? {
        val meta = File(dir, "meta.json")
        if (!meta.exists()) return null
        return try {
            val o = JSONObject(meta.readText())
            val staves = o.getJSONArray("staves").let { a ->
                (0 until a.length()).map { i -> a.getJSONArray(i).let { s -> (0 until s.length()).map { s.getString(it) } } }
            }
            Section(
                id = dir.name,
                title = o.optString("title"),
                created = o.optLong("created"),
                layoutLabel = o.optString("layout"),
                staves = staves,
                myPart = o.optString("myPart").ifEmpty { null },
                totalBars = o.optInt("totalBars"),
                startBar = o.optInt("startBar"),
                barCount = o.optInt("barCount"),
                dir = dir,
                pages = o.optInt("pages", 1).coerceAtLeast(1),
                askPart = o.optBoolean("askPart"),
                imported = o.optBoolean("imported"),
                shareId = o.optString("shareId").ifEmpty { null },
                song = o.optString("song").ifEmpty { null },
                firstBar = o.optInt("firstBar", 1),
            )
        } catch (e: Exception) {
            null
        }
    }

    /** Writes meta.json; fields this version doesn't know about (from a newer save or an import) are kept. */
    fun save(s: Section) {
        val file = File(s.dir, "meta.json")
        val o = (if (file.exists()) runCatching { JSONObject(file.readText()) }.getOrNull() else null) ?: JSONObject()
        o.put("title", s.title)
            .put("created", s.created)
            .put("layout", s.layoutLabel)
            .put("staves", JSONArray(s.staves.map { JSONArray(it) }))
            .put("myPart", s.myPart ?: "")
            .put("totalBars", s.totalBars)
            .put("startBar", s.startBar)
            .put("barCount", s.barCount)
            .put("pages", s.pages)
            .put("askPart", s.askPart)
            .put("imported", s.imported)
            .put("firstBar", s.firstBar)
        if (s.shareId != null) o.put("shareId", s.shareId)
        if (s.song != null) o.put("song", s.song) else o.remove("song")
        file.writeText(o.toString(2))
    }

    /** Unpacks a shared .choirscan file (see [SectionBundle]) and returns the section. */
    fun import(input: java.io.InputStream): Section =
        load(SectionBundle.import(input, root)) ?: throw SectionBundle.BadBundle("The Choir Scan file is damaged")

    /** Packs [s] into a .choirscan file in [outDir] for the share sheet. */
    fun export(s: Section, outDir: File): File {
        outDir.mkdirs()
        outDir.listFiles()?.forEach { it.delete() }
        return File(outDir, SectionBundle.fileName(s.title, s.song)).also { SectionBundle.export(s.dir, it) }
    }

    /** Bytes the section takes on the phone: its folder (images, pages, music, readings) and its engraved clean score. */
    fun diskSize(s: Section): Long = diskSize(s.dir, cacheDir)

    /** Removes the section's folder and its engraved clean score from the cache. */
    fun delete(s: Section) {
        scoreCacheFile(cacheDir, s.practiceXml).delete()
        s.dir.deleteRecursively()
    }

    companion object {
        /** Where the clean score view keeps the engraved page of [xml] (see ScoreView's ScoreCache). */
        fun scoreCacheFile(cacheDir: File, xml: File): File =
            File(File(cacheDir, "score"), sha1(xml.absolutePath.toByteArray()) + ".json")

        fun diskSize(dir: File, cacheDir: File): Long {
            val files = dir.walkTopDown().filter { it.isFile }.sumOf { it.length() }
            val score = scoreCacheFile(cacheDir, File(dir, "practice.musicxml"))
            return files + (if (score.isFile) score.length() else 0L)
        }

        /** 0 B, 812 KB, 3.4 MB, 1.2 GB (1 KB = 1024 bytes, as Android's storage settings round). */
        fun formatSize(bytes: Long): String {
            if (bytes < 1024) return "$bytes B"
            val units = listOf("KB", "MB", "GB", "TB")
            var v = bytes / 1024.0
            var i = 0
            while (v >= 1024 && i < units.lastIndex) { v /= 1024; i++ }
            val text = if (v >= 100 || i == 0) Math.round(v).toString() else String.format(java.util.Locale.ROOT, "%.1f", v)
            return "$text ${units[i]}"
        }

        fun sha1(b: ByteArray): String =
            java.security.MessageDigest.getInstance("SHA-1").digest(b).joinToString("") { "%02x".format(it) }
    }
}
