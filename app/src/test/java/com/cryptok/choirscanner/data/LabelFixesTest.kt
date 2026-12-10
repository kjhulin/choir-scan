package com.cryptok.choirscanner.data

import com.cryptok.choirscanner.ml.PagePiece
import com.cryptok.choirscanner.ml.Placement
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files
import java.util.zip.ZipFile

class LabelFixesTest {
    private val rows = listOf(listOf(StaffRect(1f, 2f, 3f, 4f, 1), StaffRect(5f, 6f, 7f, 8f, 1)))
    private val guess = StaffMap(rows, listOf(listOf(listOf("S", "A"), listOf("T", "B"))))
    private val fixed = StaffMap(rows, listOf(listOf(listOf("S"), listOf("A"))))

    @Test fun countsChangedStaves() {
        assertEquals(0, LabelFixes.changed(guess, guess))
        assertEquals(2, LabelFixes.changed(guess, fixed))
        assertEquals(0, LabelFixes.changed(null, fixed))
    }

    @Test fun keepsTheFirstGuessAfterFixes() {
        val dir = Files.createTempDirectory("section").toFile()
        SavedReading.save(dir, guess, "[]", null, guess)
        SavedReading.save(dir, fixed, "[]", null, fixed) // fixed later: the first guess stays
        assertEquals(guess, SavedReading.guess(dir))
        assertEquals(2, LabelFixes.changed(dir))
        dir.deleteRecursively()
    }

    @Test fun packsATestCase() {
        val dir = Files.createTempDirectory("section").toFile()
        File(dir, "crop.png").writeText("png")
        val page = File(dir, "page1.png").apply { writeText("p1") }
        SavedReading.save(dir, fixed, "[{\"text\":\"Sop\"}]", listOf(PagePiece(page, Placement(0, 0, 1f))), guess)
        val zip = LabelFixes.pack(dir, File(dir, "out"), "Deck the Hall!")
        assertEquals("Deck the Hall staff fixes.zip", zip.name)
        ZipFile(zip).use { z ->
            val names = z.entries().toList().map { it.name }.toSet()
            assertEquals(setOf("crop.png", "words.json", "page1.png", "expected.json"), names)
            val exp = JSONObject(z.getInputStream(z.getEntry("expected.json")).reader().readText())
            assertEquals("crop.png", exp.getString("image"))
            assertEquals("[[[\"S\"],[\"A\"]]]", exp.getJSONArray("labels").toString())
            assertEquals("[[[\"S\",\"A\"],[\"T\",\"B\"]]]", exp.getJSONArray("guess").toString())
            assertTrue(exp.getJSONArray("placements").getJSONObject(0).getString("file") == "page1.png")
        }
        dir.deleteRecursively()
    }
}
