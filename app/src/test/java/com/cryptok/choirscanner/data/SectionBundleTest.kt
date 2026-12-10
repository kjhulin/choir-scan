package com.cryptok.choirscanner.data

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

class SectionBundleTest {
    @get:Rule
    val tmp = TemporaryFolder()

    private fun section(root: File, myPart: String = "T"): File {
        val dir = File(root, "orig-id").apply { mkdirs() }
        File(dir, "meta.json").writeText(
            JSONObject().put("title", "Joseph's Carol").put("created", 5L).put("layout", "SATB")
                .put("staves", JSONArray(listOf(JSONArray(listOf("S")), JSONArray(listOf("A")))))
                .put("myPart", myPart).put("startBar", 0).put("barCount", 10).toString(),
        )
        File(dir, "practice.musicxml").writeText("<score-partwise/>")
        File(dir, "full.musicxml").writeText("<score-partwise full/>")
        File(dir, "crop.png").writeBytes(byteArrayOf(1, 2, 3))
        File(dir, "positions.json").writeText("{}")
        File(dir, "page1.png").writeBytes(byteArrayOf(9)) // work file, not shared
        return dir
    }

    private fun meta(dir: File) = JSONObject(File(dir, "meta.json").readText())

    @Test
    fun roundTripLeavesThePartToTheSinger() {
        val mine = tmp.newFolder("mine")
        val bundle = File(tmp.root, "x.choirscan")
        SectionBundle.export(section(mine), bundle)
        assertTrue(SectionBundle.looksLikeZip(bundle.readBytes().copyOf(4)))

        val theirs = tmp.newFolder("theirs")
        val dir = bundle.inputStream().use { SectionBundle.import(it, theirs, now = 42L) }
        assertEquals("<score-partwise/>", File(dir, "practice.musicxml").readText())
        assertEquals(listOf(1, 2, 3), File(dir, "crop.png").readBytes().map { it.toInt() })
        assertTrue(File(dir, "positions.json").isFile)
        assertFalse(File(dir, "page1.png").exists())
        val m = meta(dir)
        assertEquals("", m.getString("myPart"))
        assertTrue(m.getBoolean("askPart"))
        assertTrue(m.getBoolean("imported"))
        assertEquals("orig-id", m.getString("shareId"))
        assertEquals(42L, m.getLong("created"))
        assertEquals("Joseph's Carol", m.getString("title"))
        // No half-unpacked folders left behind
        assertEquals(listOf(dir.name), theirs.list()!!.toList())
    }

    @Test
    fun aNewerCopyUpdatesTheSectionAndKeepsTheChosenPart() {
        val mine = tmp.newFolder("mine")
        val src = section(mine)
        val bundle = File(tmp.root, "x.choirscan")
        SectionBundle.export(src, bundle)
        val theirs = tmp.newFolder("theirs")
        val dir = bundle.inputStream().use { SectionBundle.import(it, theirs, now = 42L) }
        File(dir, "meta.json").writeText(meta(dir).put("myPart", "B").put("askPart", false).toString())

        // The sender fixes notes and shares again
        File(src, "practice.musicxml").writeText("<score-partwise fixed/>")
        SectionBundle.export(src, bundle)
        val again = bundle.inputStream().use { SectionBundle.import(it, theirs, now = 99L) }
        assertEquals(dir, again)
        assertEquals("<score-partwise fixed/>", File(dir, "practice.musicxml").readText())
        assertEquals("B", meta(dir).getString("myPart"))
        assertFalse(meta(dir).getBoolean("askPart"))
        assertEquals(42L, meta(dir).getLong("created"))
        assertEquals(1, theirs.list()!!.size)
    }

    private fun zip(vararg entries: Pair<String, String>): ByteArray {
        val out = ByteArrayOutputStream()
        ZipOutputStream(out).use { z -> for ((n, t) in entries) { z.putNextEntry(ZipEntry(n)); z.write(t.toByteArray()); z.closeEntry() } }
        return out.toByteArray()
    }

    @Test
    fun otherZipsAreRefusedAndNothingIsLeft() {
        val root = tmp.newFolder("r")
        for (bytes in listOf(
            zip("readme.txt" to "hi"),
            zip("choirscan.json" to """{"format":1}""", "meta.json" to """{"staves":[]}"""), // no music
            zip("choirscan.json" to """{"format":99}""", "meta.json" to """{"staves":[]}""", "practice.musicxml" to "<x/>"),
            "not a zip at all".toByteArray(),
        )) {
            try {
                SectionBundle.import(bytes.inputStream(), root)
                fail("should be refused")
            } catch (e: SectionBundle.BadBundle) {
                // expected
            }
        }
        assertEquals(0, root.list()!!.size)
    }

    @Test
    fun pathsInTheZipCannotEscapeTheSection() {
        val root = tmp.newFolder("sections")
        val bytes = zip(
            "choirscan.json" to """{"format":1}""",
            "meta.json" to """{"staves":[["S"]]}""",
            "practice.musicxml" to "<x/>",
            "../evil.txt" to "x",
            "sub/meta.json" to "x",
        )
        val dir = SectionBundle.import(bytes.inputStream(), root)
        assertFalse(File(tmp.root, "evil.txt").exists())
        assertEquals(setOf("meta.json", "practice.musicxml"), dir.list()!!.toSet())
    }

    @Test
    fun fileNamesComeFromTheTitle() {
        assertEquals("Joseph's Carol.choirscan", SectionBundle.fileName("Joseph's Carol"))
        assertEquals("Section.choirscan", SectionBundle.fileName("  "))
        assertEquals("AC DC.choirscan", SectionBundle.fileName("AC/DC"))
    }

    @Test
    fun fileNamesStartWithTheSong() {
        assertEquals("Joseph's Carol.choirscan", SectionBundle.fileName("Joseph's Carol", "Joseph's Carol"))
        assertEquals("Joseph's Carol, bars 37-46.choirscan", SectionBundle.fileName("Joseph's Carol, bars 37-46", "Joseph's Carol"))
        assertEquals("Joseph's Carol - Tenor entry.choirscan", SectionBundle.fileName("Tenor entry", "Joseph's Carol"))
        assertEquals("Riu, riu, chiu.choirscan", SectionBundle.fileName("", "Riu, riu, chiu"))
    }
}
