package com.cryptok.choirscanner.data

import com.cryptok.choirscanner.data.SongTitle.Word
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class SongTitleTest {
    private val w = 2100
    private val h = 2700

    /** Words of one line of text, [size] px tall, starting at [left], about 0.55 em per letter. */
    private fun line(text: String, top: Int, size: Int, left: Int): List<Word> {
        var x = left
        return text.split(' ').map { t ->
            val width = (t.length * size * 0.55).toInt()
            Word(t, x, top, x + width, top + size).also { x += width + size / 3 }
        }
    }

    /** A page of lyrics under the staves: lots of ordinary-sized words. */
    private fun lyrics(from: Int = 500): List<Word> = (0 until 12).flatMap { i ->
        line("Glo ri a in ex cel sis De o", from + i * 180, 42, 200)
    }

    @Test
    fun theBigCentredLineAtTheTopIsTheTitle() {
        val page = line("15", 54, 69, 1884) + line("Bb", 71, 60, 132) +
            line("Carol of the Bells", 108, 79, 800) +
            line("Words & music by M. Leontovich", 173, 41, 1530) +
            line("Ukrainian Christmas Carol", 194, 41, 846) + lyrics()
        assertEquals("Carol of the Bells", SongTitle.fromWords(page, w, h))
    }

    @Test
    fun wordsAreReadLeftToRightAndShoutingIsCalmed() {
        val title = line("RIU, RIU, CHIU", 172, 69, 880).reversed()
        assertEquals("Riu, Riu, Chiu", SongTitle.fromWords(title + lyrics(), w, h))
    }

    @Test
    fun aTitleOverTwoLinesIsJoined() {
        val page = line("The Lamb", 120, 80, 850) + line("of God", 215, 78, 880) +
            line("John Smith", 330, 40, 1600) + lyrics()
        assertEquals("The Lamb of God", SongTitle.fromWords(page, w, h))
    }

    @Test
    fun anEbookNavigationBarAcrossTheTopIsNotTheTitle() {
        // A hymnal eBook prints its links above every song, bigger than the song's name (in small caps)
        val page = line("Home Table of Contents 1-299 300-599 600-782 Indexes", 15, 56, 90) +
            line("WORSHIP & PRAISE", 130, 26, 1480) + line("541", 200, 45, 290) +
            line("MORNING HYMN", 204, 41, 890) + line("Verses: Not too fast", 325, 36, 290) +
            (0 until 12).flatMap { i -> line("Glo ri a in ex cel sis De o", 560 + i * 150, 32, 200) }
        assertEquals("Morning Hymn", SongTitle.fromWords(page, w, h))
        val bars = line("Home | Contents | Index", 15, 56, 600) + line("Morning Hymn", 204, 60, 890) + lyrics()
        assertEquals("Morning Hymn", SongTitle.fromWords(bars, w, h))
    }

    @Test
    fun pagesFromTheMiddleOfThePieceHaveNoTitle() {
        // Only page numbers, dynamics and lyrics, all about the same size
        val page = line("4", 110, 35, 170) + line("mp", 208, 45, 1351) + lyrics(300)
        assertNull(SongTitle.fromWords(page, w, h))
    }

    @Test
    fun bigTextOffToTheSideOrLowDownIsNotTheTitle() {
        assertNull(SongTitle.fromWords(line("Allegro", 150, 70, 150) + lyrics(), w, h))
        assertNull(SongTitle.fromWords(line("Copyright 2024 Choir Press", 2500, 80, 600) + lyrics(), w, h))
        assertNull(SongTitle.fromWords(line("Grand Finale", 2000, 90, 800) + lyrics(), w, h))
    }

    @Test
    fun theFileNameIsUsedWhenThePageHasNoTitle() {
        assertEquals("Do You Hear What I Hear", SongTitle.guess("[]", w, h, "1733556000000-Do-You-Hear-What-I-Hear-Acapella-Satb.Pdf"))
        val json = """[{"text":"Joseph's","left":800,"top":100,"right":1050,"bottom":180},
            {"text":"Carol","left":1080,"top":101,"right":1260,"bottom":180},
            {"text":"la","left":200,"top":800,"right":240,"bottom":840},
            {"text":"la","left":300,"top":800,"right":340,"bottom":840},
            {"text":"la","left":400,"top":800,"right":440,"bottom":840}]"""
        assertEquals("Joseph's Carol", SongTitle.guess(json, w, h, "scan.pdf"))
    }

    @Test
    fun fileNamesAreTidied() {
        assertEquals("Do You Hear What I Hear", SongTitle.fromFileName("Do-You-Hear-What-I-Hear-Acapella-Satb.Pdf"))
        assertEquals("Josephs Carol", SongTitle.fromFileName("Josephs_Carol_SATB_a_cappella.pdf"))
        assertEquals("Carol of the Bells", SongTitle.fromFileName("carol_of_the_bells-full_score-v2.pdf"))
        assertEquals("Riu Riu Chiu", SongTitle.fromFileName("RIU RIU CHIU.pdf"))
        assertEquals("Rutter - Joseph's Carol", SongTitle.fromFileName("Rutter - Joseph's Carol - SATB.pdf"))
        assertEquals("Silent Night", SongTitle.fromFileName("05 Silent Night.pdf"))
    }

    @Test
    fun namesThatSayNothingAreIgnored() {
        assertNull(SongTitle.fromFileName("IMG_20241205_1234.jpg"))
        assertNull(SongTitle.fromFileName("1733556000000-shared"))
        assertNull(SongTitle.fromFileName("scan 3.pdf"))
        assertNull(SongTitle.fromFileName("DOCUMENT_SCAN_0_2024.jpg"))
        assertNull(SongTitle.fromFileName("12.pdf"))
        assertNull(SongTitle.fromFileName(null))
    }
    @Test
    fun aHymnalsNumberedHeadingAtTheTopLeftIsTheTitle() {
        // A photo of a printed hymnal: "242 SING OF MARY" in small caps over the left end of the
        // first staff, hardly bigger than the lyrics; the number is no part of the name
        val lyricLines = (0 until 16).flatMap { i -> line("1. Sing of Ma ry, pure and low ly, Vir gin", 420 + i * 160, 48, 420) }
        val heading = listOf(
            Word("242", 250, 300, 345, 352),
            Word("SING", 362, 300, 500, 352), Word("OF", 515, 312, 575, 352), Word("MARY", 590, 300, 760, 352),
        )
        assertEquals("Sing of Mary", SongTitle.fromWords(heading + lyricLines, 2400, 3201))
        // Read run together, and with the lyrics' verse numbers and bar numbers left alone
        val joined = listOf(Word("242SING", 250, 300, 500, 352), Word("OF", 515, 312, 575, 352), Word("MARY", 590, 300, 760, 352))
        assertEquals("Sing of Mary", SongTitle.fromWords(joined + lyricLines, 2400, 3201))
    }

    @Test
    fun aNumberAndWordsBelowTheTitleAreNotAHeading() {
        // A bar number with a word beside it, under the real (centred) title
        val page = line("The Lamb of God", 120, 80, 800) + line("12 Gloria in excelsis", 300, 42, 200) + lyrics()
        assertEquals("The Lamb of God", SongTitle.fromWords(page, w, h))
    }
}
