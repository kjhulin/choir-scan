package com.cryptok.choirscanner.data

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.DataInputStream
import java.io.File

/**
 * Song names read from real scores that can't live in this repository (the private test folder of
 * tests/test_private_scores.py, set in CHOIRSCAN_PRIVATE_SCORES). Each case whose expected.json has
 * "song" is checked against its first page: "placements"[0] (a section sent from the app) or "pages"[0],
 * with the words in "words" (or that page's .words.json). Skipped when the folder isn't there.
 */
class SongTitlePrivateTest {
    @Test
    fun songNamesOnPrivateScores() {
        val root = System.getenv("CHOIRSCAN_PRIVATE_SCORES")?.let(::File)
        assumeTrue(root != null && root.isDirectory)
        val cases = root!!.listFiles()!!.filter { File(it, "expected.json").isFile }.sortedBy { it.name }
        var checked = 0
        for (dir in cases) {
            val exp = JSONObject(File(dir, "expected.json").readText())
            if (!exp.has("song")) continue
            val page = exp.optJSONArray("placements")?.getJSONObject(0)?.getString("file")
                ?: exp.getJSONArray("pages").getString(0)
            val (width, height) = pngSize(File(dir, page))
            val wordsFile = File(dir, exp.optString("words", page.substringBeforeLast('.') + ".words.json"))
            // A section's words cover all its pages, joined top to bottom: keep the first page's
            val words = SongTitle.parse(wordsFile.readText()).filter { it.top < height }
            assertEquals(dir.name, exp.getString("song"), SongTitle.fromWords(words, width, height))
            checked++
        }
        println("Song names checked on $checked private scores")
    }

    /** A PNG's width and height, from its header (javax.imageio isn't there in Android unit tests). */
    private fun pngSize(file: File): Pair<Int, Int> = DataInputStream(file.inputStream().buffered()).use { s ->
        val signature = ByteArray(8).also { s.readFully(it) }
        require(signature.contentEquals(byteArrayOf(-119, 80, 78, 71, 13, 10, 26, 10))) { "$file is not a PNG" }
        s.readInt() // IHDR length
        s.readInt() // "IHDR"
        s.readInt() to s.readInt()
    }
}
