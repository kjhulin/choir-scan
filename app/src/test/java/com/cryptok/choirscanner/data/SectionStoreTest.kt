package com.cryptok.choirscanner.data

import org.junit.Assert.assertEquals
import org.junit.Test
import java.nio.file.Files

class SectionStoreTest {
    @Test
    fun formatsSizes() {
        assertEquals("0 B", SectionStore.formatSize(0))
        assertEquals("1023 B", SectionStore.formatSize(1023))
        assertEquals("1 KB", SectionStore.formatSize(1024))
        assertEquals("812 KB", SectionStore.formatSize(812L * 1024))
        assertEquals("3.4 MB", SectionStore.formatSize((3.4 * 1024 * 1024).toLong()))
        assertEquals("150 MB", SectionStore.formatSize(150L * 1024 * 1024))
        assertEquals("1.2 GB", SectionStore.formatSize((1.2 * 1024 * 1024 * 1024).toLong()))
    }

    @Test
    fun sizeCountsFolderAndEngravedScore() {
        val root = Files.createTempDirectory("store").toFile()
        try {
            val dir = root.resolve("sections/abc").apply { mkdirs() }
            dir.resolve("crop.png").writeBytes(ByteArray(1000))
            dir.resolve("practice.musicxml").writeBytes(ByteArray(200))
            dir.resolve("pages").mkdirs()
            dir.resolve("pages/page1.png").writeBytes(ByteArray(50))
            val cache = root.resolve("cache")
            assertEquals(1250L, SectionStore.diskSize(dir, cache))

            val engraved = SectionStore.scoreCacheFile(cache, dir.resolve("practice.musicxml"))
            engraved.parentFile!!.mkdirs()
            engraved.writeBytes(ByteArray(7))
            assertEquals(1257L, SectionStore.diskSize(dir, cache))
        } finally {
            root.deleteRecursively()
        }
    }
}
