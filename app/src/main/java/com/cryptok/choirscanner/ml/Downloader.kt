package com.cryptok.choirscanner.ml

import java.io.File
import java.io.IOException
import java.io.InterruptedIOException
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * Downloads one file that survives a dropped connection: bytes go to `<dest>.part`, a later try
 * (in this run, or after the app was closed) asks the server for the rest with a Range header,
 * and the finished file must match its size and SHA-256 before it becomes [dest]. Each url is
 * tried in turn; network errors and server errors are retried with a growing pause, other HTTP
 * errors (404 and the like) and a wrong checksum move on to the next url. Plain JVM, no Android.
 */
class Downloader(
    private val attempts: Int = 4,
    private val pauseMs: (attempt: Int) -> Long = { 2_000L shl (it - 1) },  // 2, 4, 8 s
    private val sleep: (Long) -> Unit = { Thread.sleep(it) },
    private val open: (String) -> HttpURLConnection = { URL(it).openConnection() as HttpURLConnection },
) {
    class Failed(message: String, cause: Throwable? = null) : IOException(message, cause)

    /** Stop for good: a 4xx answer or bad bytes from this url. */
    private class Skip(message: String) : IOException(message)

    /** Set from another thread to stop between reads; the part file is kept for next time. */
    @Volatile var cancelled = false

    /** progress(bytesDone, bytesTotal), bytesTotal 0 when unknown. */
    fun fetch(urls: List<String>, dest: File, sha256: String, size: Long, progress: (Long, Long) -> Unit) {
        val part = File(dest.path + ".part")
        dest.parentFile?.mkdirs()  // the folder may have been removed while the app ran
        var last: IOException? = null
        for (url in urls) {
            for (attempt in 1..attempts) {
                if (cancelled) throw InterruptedIOException("Download stopped")
                try {
                    get(url, part, size, progress)
                    check(part, sha256, size)
                    if (dest.exists()) dest.delete()
                    if (!part.renameTo(dest)) throw IOException("Couldn't save ${dest.name}")
                    return
                } catch (e: Skip) {
                    last = e
                    break
                } catch (e: InterruptedIOException) {
                    if (cancelled) throw e
                    last = e  // a timeout: retry
                } catch (e: IOException) {
                    last = e
                }
                if (attempt < attempts) sleep(pauseMs(attempt))
            }
        }
        throw Failed(last?.message ?: "Download failed", last)
    }

    private fun get(url: String, part: File, size: Long, progress: (Long, Long) -> Unit) {
        var have = if (part.exists()) part.length() else 0L
        if (size > 0 && have > size) { part.delete(); have = 0 }
        if (size > 0 && have == size) return  // finished before; check() decides
        val conn = open(url).apply {
            instanceFollowRedirects = true
            connectTimeout = 30_000
            readTimeout = 60_000
            if (have > 0) setRequestProperty("Range", "bytes=$have-")
        }
        try {
            val code = conn.responseCode
            val append = when {
                code == 206 && have > 0 && rangeStart(conn) == have -> true
                code in 200..299 -> false  // whole file (server ignored the Range): start over
                code == 416 -> { part.delete(); throw IOException("Server refused to resume ($code)") }
                code in 400..499 -> throw Skip("Download failed ($code)")
                else -> throw IOException("Download failed ($code)")
            }
            if (!append) have = 0
            val total = if (size > 0) size else conn.contentLengthLong.let { if (it > 0) it + have else 0 }
            conn.inputStream.use { input ->
                java.io.FileOutputStream(part, append).use { out ->
                    val buf = ByteArray(1 shl 16)
                    var done = have
                    var shown = 0L
                    while (true) {
                        if (cancelled) throw InterruptedIOException("Download stopped")
                        val n = input.read(buf)
                        if (n < 0) break
                        out.write(buf, 0, n)
                        done += n
                        if (size in 1 until done) throw Skip("Download is larger than expected")
                        if (done - shown > 256 * 1024) { progress(done, total); shown = done }
                    }
                    progress(done, total)
                }
            }
        } finally {
            conn.disconnect()
        }
    }

    private fun rangeStart(conn: HttpURLConnection): Long? =
        conn.getHeaderField("Content-Range")?.let { Regex("""bytes (\d+)-""").find(it)?.groupValues?.get(1)?.toLongOrNull() }

    private fun check(part: File, sha256: String, size: Long) {
        if (size > 0 && part.length() < size) throw IOException("Connection closed early (${part.length()} of $size bytes)")
        if (sha256.isNotEmpty() && sha256Of(part) != sha256.lowercase()) {
            part.delete()
            throw Skip("The download was damaged (checksum didn't match)")
        }
    }

    companion object {
        fun sha256Of(file: File): String {
            val md = MessageDigest.getInstance("SHA-256")
            file.inputStream().use { input ->
                val buf = ByteArray(1 shl 16)
                while (true) {
                    val n = input.read(buf)
                    if (n < 0) break
                    md.update(buf, 0, n)
                }
            }
            return md.digest().joinToString("") { "%02x".format(it) }
        }
    }
}
