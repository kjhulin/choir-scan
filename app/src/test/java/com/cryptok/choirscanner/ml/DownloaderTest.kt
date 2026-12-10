package com.cryptok.choirscanner.ml

import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.io.File
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.nio.file.Files
import java.security.MessageDigest
import kotlin.concurrent.thread
import kotlin.random.Random

class DownloaderTest {
    private val body = Random(7).nextBytes(1_000_000)
    private val sha = MessageDigest.getInstance("SHA-256").digest(body).joinToString("") { "%02x".format(it) }
    private val dir: File = Files.createTempDirectory("dl").toFile()
    private val dest = File(dir, "model.zip")
    private val requests = java.util.Collections.synchronizedList(mutableListOf<String>())  // "path range"

    /**
     * A tiny HTTP/1.0 server on a plain socket (Android unit tests don't have jdk.httpserver).
     * /good serves body with Range; /cut drops the connection half way once; /norange ignores
     * Range; /bad serves other bytes; /missing is 404; /broken is 503.
     */
    @Volatile private var cutOnce = true
    private val socket = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
    private val serverThread = thread(isDaemon = true) {
        while (!socket.isClosed) {
            val client = try { socket.accept() } catch (e: java.io.IOException) { break }
            client.use { serve(it) }
        }
    }
    private fun url(path: String) = "http://127.0.0.1:${socket.localPort}$path"

    private fun serve(client: Socket) {
        val input = client.getInputStream().bufferedReader(Charsets.ISO_8859_1)
        val path = input.readLine()?.split(" ")?.getOrNull(1) ?: return
        var range: String? = null
        while (true) {
            val line = input.readLine() ?: break
            if (line.isEmpty()) break
            if (line.startsWith("Range:", ignoreCase = true)) range = line.substringAfter(":").trim()
        }
        requests.add("$path ${range ?: "-"}")
        val out = client.getOutputStream()
        fun head(code: Int, length: Int, extra: String = "") {
            val reason = mapOf(200 to "OK", 206 to "Partial Content", 404 to "Not Found", 503 to "Unavailable")[code]
            out.write("HTTP/1.0 $code $reason\r\nContent-Length: $length\r\n$extra\r\n".toByteArray(Charsets.ISO_8859_1))
        }
        when (path) {
            "/missing" -> { head(404, 0); return }
            "/broken" -> { head(503, 0); return }
            "/bad" -> { val b = body.copyOf().also { it[10] = (it[10] + 1).toByte() }; head(200, b.size); out.write(b); return }
        }
        val from = if (range != null && path != "/norange") Regex("""bytes=(\d+)-""").find(range)!!.groupValues[1].toInt() else 0
        val bytes = body.copyOfRange(from, body.size)
        val extra = if (from > 0) "Content-Range: bytes $from-${body.size - 1}/${body.size}\r\n" else ""
        head(if (from > 0) 206 else 200, bytes.size, extra)
        if (path == "/cut" && cutOnce) {
            cutOnce = false
            out.write(bytes, 0, bytes.size / 2)  // then the connection drops mid-file
        } else {
            out.write(bytes)
        }
        out.flush()
    }

    @After fun stop() { socket.close(); serverThread.join(1_000); dir.deleteRecursively() }

    private val pauses = mutableListOf<Long>()
    private fun downloader() = Downloader(attempts = 3, sleep = { pauses.add(it) })

    @Test fun downloadsAndChecks() {
        var last = 0L
        downloader().fetch(listOf(url("/good")), dest, sha, body.size.toLong()) { done, total -> last = done; assertEquals(body.size.toLong(), total) }
        assertArrayEquals(body, dest.readBytes())
        assertEquals(body.size.toLong(), last)
        assertFalse(File(dest.path + ".part").exists())
    }

    @Test fun resumesAfterDroppedConnection() {
        downloader().fetch(listOf(url("/cut")), dest, sha, body.size.toLong()) { _, _ -> }
        assertArrayEquals(body, dest.readBytes())
        assertEquals("/cut -", requests[0])
        assertTrue(requests[1], requests[1].startsWith("/cut bytes=") && !requests[1].endsWith("bytes=0-"))
        assertEquals(1, pauses.size)
    }

    @Test fun resumesPartLeftFromLastRun() {
        File(dest.path + ".part").writeBytes(body.copyOfRange(0, 300_000))
        downloader().fetch(listOf(url("/good")), dest, sha, body.size.toLong()) { _, _ -> }
        assertArrayEquals(body, dest.readBytes())
        assertEquals(listOf("/good bytes=300000-"), requests)
    }

    @Test fun serverIgnoringRangeStartsOver() {
        File(dest.path + ".part").writeBytes(body.copyOfRange(0, 300_000))
        downloader().fetch(listOf(url("/norange")), dest, sha, body.size.toLong()) { _, _ -> }
        assertArrayEquals(body, dest.readBytes())
    }

    @Test fun missingMirrorFallsBackWithoutRetrying() {
        downloader().fetch(listOf(url("/missing"), url("/good")), dest, sha, body.size.toLong()) { _, _ -> }
        assertArrayEquals(body, dest.readBytes())
        assertEquals(listOf("/missing -", "/good -"), requests)
    }

    @Test fun serverErrorIsRetriedThenFallsBack() {
        downloader().fetch(listOf(url("/broken"), url("/good")), dest, sha, body.size.toLong()) { _, _ -> }
        assertArrayEquals(body, dest.readBytes())
        assertEquals(3, requests.count { it.startsWith("/broken") })
        assertEquals(2, pauses.size)
    }

    @Test fun wrongChecksumIsRejected() {
        try {
            downloader().fetch(listOf(url("/bad")), dest, sha, body.size.toLong()) { _, _ -> }
            fail("bad bytes accepted")
        } catch (e: Downloader.Failed) {
            assertTrue(e.message!!, e.message!!.contains("checksum"))
        }
        assertFalse(dest.exists())
        assertFalse(File(dest.path + ".part").exists())
        downloader().fetch(listOf(url("/bad"), url("/good")), dest, sha, body.size.toLong()) { _, _ -> }
        assertArrayEquals(body, dest.readBytes())
    }
}
