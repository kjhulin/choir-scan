package com.cryptok.choirscanner.data

import com.cryptok.choirscanner.ml.PagePiece
import com.cryptok.choirscanner.ml.Placement
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.io.File
import java.nio.file.Files

class SavedReadingTest {
    @Test fun keepsTheStaffMapWordsAndPages() {
        val dir = Files.createTempDirectory("section").toFile()
        val map = StaffMap(
            listOf(listOf(StaffRect(1f, 2f, 3f, 4f, 1), StaffRect(5f, 6f, 7f, 8f, 2))),
            listOf(listOf(listOf("Solo"), listOf("PnoR"), listOf("PnoL"))),
        )
        val page = File(dir, "page1.png").apply { writeText("png") }
        SavedReading.save(dir, map, "[{\"text\":\"Solo\"}]", listOf(PagePiece(page, Placement(0, 120, 0.5f))))
        assertEquals(map, SavedReading.map(dir))
        assertEquals("[{\"text\":\"Solo\"}]", SavedReading.words(dir))
        assertEquals(listOf(PagePiece(page, Placement(0, 120, 0.5f))), SavedReading.pages(dir))
        page.delete() // a page file gone: read the joined crop instead
        assertNull(SavedReading.pages(dir))
        dir.deleteRecursively()
    }

    @Test fun nothingSavedForOldSections() {
        val dir = Files.createTempDirectory("old").toFile()
        assertNull(SavedReading.map(dir))
        assertNull(SavedReading.words(dir))
        assertNull(SavedReading.pages(dir))
        dir.deleteRecursively()
    }
}
