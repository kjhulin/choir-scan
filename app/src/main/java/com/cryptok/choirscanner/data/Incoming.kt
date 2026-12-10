package com.cryptok.choirscanner.data

import android.content.ContentResolver
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.OpenableColumns
import java.io.File

/**
 * PDFs, photos and shared practice sections (.choirscan) handed to Choir Scan by other apps ("Open with", the share sheet) or picked in the app.
 *
 * Those come as content:// links that only work while the sending app's permission lasts, so the file is
 * copied into the app first. The PDF can then be read again later in the same section (another page,
 * the whole score, going back) without asking the other app.
 */
object Incoming {
    /** BUNDLE is a zip: a shared Choir Scan section (.choirscan), see [SectionBundle]. */
    enum class Kind { PDF, IMAGE, BUNDLE, UNKNOWN }

    /** How many imported files to keep; older ones are removed on each import. */
    private const val KEEP = 5

    /** The file another app sent, from a VIEW, SEND or SEND_MULTIPLE intent (the first PDF or image). */
    fun uriFrom(intent: Intent): Pair<Uri, String?>? {
        val uri: Uri? = when (intent.action) {
            Intent.ACTION_VIEW -> intent.data
            Intent.ACTION_SEND -> stream(intent) ?: intent.clipData?.takeIf { it.itemCount > 0 }?.getItemAt(0)?.uri
            Intent.ACTION_SEND_MULTIPLE -> streams(intent).firstOrNull()
                ?: intent.clipData?.takeIf { it.itemCount > 0 }?.getItemAt(0)?.uri
            else -> null
        }
        return uri?.let { it to intent.type }
    }

    @Suppress("DEPRECATION")
    private fun stream(intent: Intent): Uri? =
        if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
        else intent.getParcelableExtra(Intent.EXTRA_STREAM)

    @Suppress("DEPRECATION")
    private fun streams(intent: Intent): List<Uri> =
        (if (Build.VERSION.SDK_INT >= 33) intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM, Uri::class.java)
        else intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM)) ?: emptyList()

    /**
     * Copies [uri] into the app (filesDir/incoming) and returns the copy and what it is. Files already
     * in the app are returned as they are. Call off the main thread.
     */
    fun copyIn(context: Context, uri: Uri, typeHint: String? = null): Pair<File, Kind> {
        val dir = File(context.filesDir, "incoming").apply { mkdirs() }
        if (uri.scheme == ContentResolver.SCHEME_FILE) {
            val f = File(uri.path!!)
            if (f.parentFile?.canonicalPath == dir.canonicalPath) return f to kindOf(f, typeHint)
        }
        val resolver = context.contentResolver
        val name = safeName(displayName(context, uri) ?: uri.lastPathSegment)
        val out = File(dir, "${System.currentTimeMillis()}-$name")
        val tmp = File(dir, out.name + ".part")
        try {
            (resolver.openInputStream(uri) ?: error("The other app didn't hand over the file"))
                .use { input -> tmp.outputStream().use { input.copyTo(it, 1 shl 16) } }
            if (!tmp.renameTo(out)) error("Couldn't save the file")
        } finally {
            tmp.delete()
        }
        prune(dir, keep = out)
        val type = typeHint?.takeUnless { it == "*/*" || it == "application/octet-stream" }
            ?: runCatching { resolver.getType(uri) }.getOrNull()
        return out to kindOf(out, type)
    }

    private fun kindOf(file: File, type: String?): Kind {
        val head = ByteArray(16)
        val n = file.inputStream().use { it.read(head) }.coerceAtLeast(0)
        return sniff(head.copyOf(n), type, file.name)
    }

    /** What a file is, from its first bytes; the MIME type and name are only used when those say nothing. */
    fun sniff(head: ByteArray, mimeType: String?, name: String?): Kind {
        fun starts(vararg b: Int) = head.size >= b.size && b.indices.all { head[it] == b[it].toByte() }
        // PDFs may have a little junk before the header; the spec allows it within the first 1024 bytes.
        val text = String(head, Charsets.ISO_8859_1)
        return when {
            text.contains("%PDF-") -> Kind.PDF
            SectionBundle.looksLikeZip(head) -> Kind.BUNDLE
            starts(0xFF, 0xD8, 0xFF) -> Kind.IMAGE // JPEG
            starts(0x89, 'P'.code, 'N'.code, 'G'.code) -> Kind.IMAGE
            starts('G'.code, 'I'.code, 'F'.code) -> Kind.IMAGE
            starts('R'.code, 'I'.code, 'F'.code, 'F'.code) && text.startsWith("RIFF") && text.substring(8).startsWith("WEBP") -> Kind.IMAGE
            text.length >= 12 && text.substring(4, 8) == "ftyp" -> Kind.IMAGE // HEIC/AVIF
            mimeType == "application/pdf" -> Kind.PDF
            mimeType?.startsWith("image/") == true -> Kind.IMAGE
            name?.lowercase()?.endsWith(".pdf") == true -> Kind.PDF
            name?.lowercase()?.endsWith(".${SectionBundle.EXTENSION}") == true -> Kind.BUNDLE
            else -> Kind.UNKNOWN
        }
    }

    /** A file name that is safe to put on disk, keeping the original name where possible. */
    fun safeName(raw: String?): String {
        val base = raw?.substringAfterLast('/')?.replace(Regex("[^\\p{L}\\p{N}._ ',-]"), "_")?.trim()?.trimStart('.')
        return base?.take(80)?.ifEmpty { null } ?: "shared"
    }

    /** The file's own name, as the sending app or picker gave it; for Incoming's copies, with the time in front. */
    fun nameOf(context: Context, uri: Uri): String? =
        if (uri.scheme == ContentResolver.SCHEME_FILE) uri.lastPathSegment else displayName(context, uri)

    private fun displayName(context: Context, uri: Uri): String? = runCatching {
        context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
            if (c.moveToFirst()) c.getString(0) else null
        }
    }.getOrNull()

    private fun prune(dir: File, keep: File) {
        val files = dir.listFiles()?.filter { it.isFile && it != keep }?.sortedByDescending { it.lastModified() } ?: return
        files.drop(KEEP - 1).forEach { it.delete() }
    }
}
