package com.cryptok.choirscanner.data

import org.junit.Assert.assertEquals
import org.junit.Test

class IncomingTest {
    private fun bytes(vararg b: Int) = ByteArray(b.size) { b[it].toByte() }

    @Test
    fun pdfIsFoundByItsHeaderWhateverTheTypeSays() {
        val head = "%PDF-1.7\n%âãÏÓ".toByteArray(Charsets.ISO_8859_1)
        assertEquals(Incoming.Kind.PDF, Incoming.sniff(head, "application/octet-stream", "attachment"))
        assertEquals(Incoming.Kind.PDF, Incoming.sniff(head, "image/jpeg", null))
        // A few junk bytes before the header are allowed
        assertEquals(Incoming.Kind.PDF, Incoming.sniff("\r\n%PDF-1.4".toByteArray(), null, null))
    }

    @Test
    fun imagesAreFoundByTheirHeaders() {
        assertEquals(Incoming.Kind.IMAGE, Incoming.sniff(bytes(0xFF, 0xD8, 0xFF, 0xE0), "application/pdf", null))
        assertEquals(Incoming.Kind.IMAGE, Incoming.sniff(bytes(0x89, 'P'.code, 'N'.code, 'G'.code, 13, 10), null, null))
        assertEquals(Incoming.Kind.IMAGE, Incoming.sniff("RIFF\u0000\u0000\u0000\u0000WEBPVP8 ".toByteArray(Charsets.ISO_8859_1), null, null))
        assertEquals(Incoming.Kind.IMAGE, Incoming.sniff("\u0000\u0000\u0000\u0018ftypheic".toByteArray(Charsets.ISO_8859_1), null, null))
    }

    @Test
    fun typeAndNameAreUsedWhenTheBytesSayNothing() {
        val junk = "hello world".toByteArray()
        assertEquals(Incoming.Kind.PDF, Incoming.sniff(junk, "application/pdf", null))
        assertEquals(Incoming.Kind.IMAGE, Incoming.sniff(junk, "image/png", null))
        assertEquals(Incoming.Kind.PDF, Incoming.sniff(junk, null, "Messiah.PDF"))
        assertEquals(Incoming.Kind.UNKNOWN, Incoming.sniff(junk, "text/plain", "notes.txt"))
        assertEquals(Incoming.Kind.UNKNOWN, Incoming.sniff(ByteArray(0), null, null))
    }

    @Test
    fun sharedSectionsAreFoundAsZips() {
        assertEquals(Incoming.Kind.BUNDLE, Incoming.sniff(bytes('P'.code, 'K'.code, 3, 4, 20, 0), "application/octet-stream", "attachment"))
        assertEquals(Incoming.Kind.BUNDLE, Incoming.sniff("hello".toByteArray(), null, "Carol.choirscan"))
    }

    @Test
    fun namesAreMadeSafe() {
        assertEquals("Rutter - Joseph's Carol.pdf", Incoming.safeName("Rutter - Joseph's Carol.pdf"))
        assertEquals("x.pdf", Incoming.safeName("../../x.pdf"))
        assertEquals("shared", Incoming.safeName(null))
        assertEquals("shared", Incoming.safeName("..."))
        assertEquals("Ave Maria, Bogoroditse.pdf", Incoming.safeName("Ave Maria, Bogoroditse.pdf"))
        assertEquals("passwd", Incoming.safeName("/etc/passwd"))
        assertEquals(80, Incoming.safeName("a".repeat(200)).length)
    }
}
