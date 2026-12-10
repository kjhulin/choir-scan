package com.cryptok.choirscanner.ml

import com.sun.net.httpserver.HttpExchange
import com.sun.net.httpserver.HttpServer
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.io.File
import java.net.InetSocketAddress
import java.nio.file.Files
import java.security.MessageDigest
import kotlin.random.Random

class DownloaderTest {
    private val body = Random(7).nextBytes(1_000_000)
    private val sha = MessageDigest.getInstance("SHA-256").digest(body).joinToString("") { "%02x".format(it) }
    private val dir: File = Files.createTempDirectory("dl").toFile()
    private val dest = File(dir, "model.zip")
    private val requests = mutableListOf<String>()  // "path range"

    /** /good serves body with Range; /cut stops after half once; /norange ignores Range; /bad serves other bytes. */
    private var cutOnce = true
    private val server = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0).apply {
        createContext("/") { ex -> serve(ex) }
        start()
    }
    private fun url(path: String) = "http://127.0.0.1:${server.address.port}$path"

    private fun serve(ex: HttpExchange) {
        val path = ex.requestURI.path
        val range = ex.requestHeaders.getFirst("Range")
        synchronized(requests) { requests.add("$path ${range ?: "-"}") }
        when (path) {
            "/missing" -> { ex.sendResponseHeaders(404, -1); ex.close(); return }
            "/broken" -> { ex.sendResponseHeaders(503, -1); ex.close(); return }
            "/bad" -> { val b = body.copyOf().also { it[10] = (it[10] + 1).toByte() }; send(ex, 200, b); return }
        }
        val from = if (range != null && path != "/norange") Regex("""bytes=(\d+)-""").find(range)!!.groupValues[1].toInt() else 0
        val bytes = body.copyOfRange(from, body.size)
        if (from > 0) ex.responseHeaders.add("Content-Range", "bytes $from-${body.size - 1}/${body.size}")
        if (path == "/cut" && cutOnce) {
            cutOnce = false
            ex.sendResponseHeaders(if (from > 0) 206 else 200, bytes.size.toLong())
            ex.responseBody.write(bytes, 0, bytes.size / 2)
            ex.responseBody.flush()
            ex.close()  // connection drops mid-file
            return
        }
        send(ex, if (from > 0) 206 else 200, bytes)
    }

    private fun send(ex: HttpExchange, code: Int, bytes: ByteArray) {
        ex.sendResponseHeaders(code, bytes.size.toLong())
        ex.responseBody.use { it.write(bytes) }
    }

    @After fun stop() { server.stop(0); dir.deleteRecursively() }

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
