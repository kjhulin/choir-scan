package com.cryptok.choirscanner.data

import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.util.UUID
import java.util.zip.ZipEntry
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream

/**
 * A saved section packed into one file (a .choirscan, which is a zip) to share with a choir.
 *
 * The file holds the scan, the recognized music and where each note sits, so the singer who opens it
 * gets the same practice track without scanning or downloading the music reader. It does not hold
 * the sender's part: each singer picks theirs in the player.
 *
 * The section keeps a share id across copies, so opening a newer version of the same file (after the
 * sender fixed notes, say) updates the copy already on the phone instead of adding a second one.
 */
object SectionBundle {
    const val EXTENSION = "choirscan"

    /** What the share sheet is told the file is. A zip type is what chat and mail apps accept most readily. */
    const val MIME = "application/zip"

    /** Marks a zip as a Choir Scan section, with the format version. */
    private const val MARKER = "choirscan.json"
    private const val FORMAT = 1

    /** Files of a section that go into the bundle. Anything else in a zip is ignored when it's opened. */
    private val FILES = listOf(
        "meta.json", "practice.musicxml", "full.musicxml", "crop.png", "positions.json",
        "practice.scan.musicxml", "positions.scan.json", "candidates.json", "checks.json",
        // What the section was read from besides the image: the words the phone's text
        // recognizer found (the lyrics) and the staff map. Lets a shared section be read again,
        // and makes a section sent in about missing lyrics a test case as it is.
        "words.json", "staffmap.json",
    )
    private val REQUIRED = setOf("meta.json", "practice.musicxml")

    /** Limits against a broken or hostile zip filling the phone. A 24-page whole score is well under these. */
    private const val MAX_FILE = 80L shl 20
    private const val MAX_TOTAL = 200L shl 20

    class BadBundle(message: String) : IOException(message)

    /** The id that ties copies of one section together on every phone it's shared to. */
    fun shareId(meta: JSONObject, dirName: String): String = meta.optString("shareId").ifEmpty { dirName }

    /**
     * A file name for the bundle: the section's name, with the song's name in front when the
     * section was renamed to something else ("Joseph's Carol - Tenor entry.choirscan").
     */
    fun fileName(title: String, song: String? = null): String {
        fun safe(t: String) = t.replace(Regex("[^\\p{L}\\p{N} .,_'-]"), " ").replace(Regex("\\s+"), " ").trim().trim('.').trim()
        val name = safe(title)
        val songName = song?.let(::safe).orEmpty()
        val full = when {
            songName.isEmpty() || name.contains(songName, ignoreCase = true) -> name
            name.isEmpty() -> songName
            else -> "$songName - $name"
        }
        return (full.take(80).trim().ifEmpty { "Section" }) + ".$EXTENSION"
    }

    /** Packs the section in [dir] into [out]. */
    fun export(dir: File, out: File) {
        val meta = JSONObject(File(dir, "meta.json").readText())
        meta.put("shareId", shareId(meta, dir.name))
        // Each singer chooses their own part
        meta.put("myPart", "")
        meta.remove("askPart")
        out.parentFile?.mkdirs()
        ZipOutputStream(out.outputStream().buffered()).use { zip ->
            zip.putNextEntry(ZipEntry(MARKER))
            zip.write(JSONObject().put("format", FORMAT).put("kind", "section").toString().toByteArray())
            zip.closeEntry()
            zip.putNextEntry(ZipEntry("meta.json"))
            zip.write(meta.toString(2).toByteArray())
            zip.closeEntry()
            for (name in FILES) {
                if (name == "meta.json") continue
                val f = File(dir, name)
                if (!f.isFile) continue
                zip.putNextEntry(ZipEntry(name))
                f.inputStream().use { it.copyTo(zip, 1 shl 16) }
                zip.closeEntry()
            }
        }
    }

    /** True when [head] (the first bytes of a file) starts like a zip. */
    fun looksLikeZip(head: ByteArray): Boolean =
        head.size >= 4 && head[0] == 'P'.code.toByte() && head[1] == 'K'.code.toByte() && head[2] == 3.toByte() && head[3] == 4.toByte()

    /**
     * Unpacks a bundle into a section folder under [sectionsRoot] and returns that folder. A section
     * with the same share id is updated in place, keeping the part its singer chose; otherwise a new
     * one is made, with no part chosen yet. Throws [BadBundle] if it isn't a Choir Scan file.
     */
    fun import(input: InputStream, sectionsRoot: File, now: Long = System.currentTimeMillis()): File {
        sectionsRoot.mkdirs()
        val tmp = File(sectionsRoot, ".import-" + UUID.randomUUID())
        tmp.mkdirs()
        try {
            var marker: JSONObject? = null
            var total = 0L
            ZipInputStream(input.buffered()).use { zip ->
                while (true) {
                    val entry = zip.nextEntry ?: break
                    val name = entry.name
                    if (entry.isDirectory || (name != MARKER && name !in FILES)) continue
                    val bytes = readCapped(zip, name)
                    total += bytes.size
                    if (total > MAX_TOTAL) throw BadBundle("The file is too big to be a practice section")
                    if (name == MARKER) marker = runCatching { JSONObject(String(bytes)) }.getOrNull()
                    else File(tmp, name).writeBytes(bytes)
                }
            }
            val m = marker ?: throw BadBundle("This isn't a Choir Scan file")
            if (m.optInt("format", 0) > FORMAT) throw BadBundle("This file was made by a newer Choir Scan. Update the app to open it.")
            for (r in REQUIRED) if (!File(tmp, r).isFile) throw BadBundle("The Choir Scan file is incomplete (no $r)")
            val meta = runCatching { JSONObject(File(tmp, "meta.json").readText()) }.getOrNull()
                ?: throw BadBundle("The Choir Scan file is damaged")
            if (meta.optJSONArray("staves") == null) throw BadBundle("The Choir Scan file is damaged")
            val id = meta.optString("shareId").ifEmpty { UUID.randomUUID().toString() }
            meta.put("shareId", id)

            val existing = findByShareId(sectionsRoot, id)
            if (existing != null) {
                // A newer copy of a section already here: keep the singer's part and their place in the list
                val old = runCatching { JSONObject(File(existing, "meta.json").readText()) }.getOrNull()
                meta.put("myPart", old?.optString("myPart").orEmpty())
                meta.put("askPart", old?.optBoolean("askPart") ?: false)
                meta.put("created", old?.optLong("created")?.takeIf { it > 0 } ?: now)
                meta.put("imported", true)
                File(tmp, "meta.json").writeText(meta.toString(2))
                for (name in FILES) File(existing, name).delete()
                for (f in tmp.listFiles().orEmpty()) {
                    if (!f.renameTo(File(existing, f.name))) f.copyTo(File(existing, f.name), overwrite = true)
                }
                return existing
            }
            meta.put("myPart", "")
            meta.put("askPart", true)
            meta.put("created", now)
            meta.put("imported", true)
            File(tmp, "meta.json").writeText(meta.toString(2))
            val dir = File(sectionsRoot, UUID.randomUUID().toString())
            if (!tmp.renameTo(dir)) throw IOException("Couldn't save the section")
            return dir
        } finally {
            tmp.deleteRecursively()
        }
    }

    private fun findByShareId(root: File, id: String): File? = root.listFiles().orEmpty().firstOrNull { d ->
        if (!d.isDirectory || d.name.startsWith(".")) return@firstOrNull false
        val meta = File(d, "meta.json")
        meta.isFile && runCatching { shareId(JSONObject(meta.readText()), d.name) == id }.getOrDefault(false)
    }

    private fun readCapped(input: InputStream, name: String): ByteArray {
        val out = java.io.ByteArrayOutputStream()
        val buf = ByteArray(1 shl 16)
        while (true) {
            val n = input.read(buf)
            if (n < 0) break
            out.write(buf, 0, n)
            if (out.size() > MAX_FILE) throw BadBundle("$name is too big to be part of a practice section")
        }
        return out.toByteArray()
    }
}
