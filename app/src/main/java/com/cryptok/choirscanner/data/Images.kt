package com.cryptok.choirscanner.data

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Rect
import android.graphics.pdf.PdfRenderer
import android.media.ExifInterface
import android.net.Uri
import android.os.ParcelFileDescriptor
import java.io.File
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

object Images {
    /** Long side of an imported page. homr works at about this size; more only costs memory. */
    private const val MAX_SIDE = 3000

    fun loadUri(context: Context, uri: Uri): Bitmap {
        val resolver = context.contentResolver
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        resolver.openInputStream(uri).use { BitmapFactory.decodeStream(it, null, bounds) }
        var sample = 1
        while (max(bounds.outWidth, bounds.outHeight) / (sample * 2) >= MAX_SIDE) sample *= 2
        val opts = BitmapFactory.Options().apply { inSampleSize = sample }
        val bmp = resolver.openInputStream(uri).use { BitmapFactory.decodeStream(it, null, opts) }
            ?: error("Could not read that image")
        val rotation = try {
            resolver.openInputStream(uri).use { s ->
                when (ExifInterface(s!!).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL)) {
                    ExifInterface.ORIENTATION_ROTATE_90 -> 90f
                    ExifInterface.ORIENTATION_ROTATE_180 -> 180f
                    ExifInterface.ORIENTATION_ROTATE_270 -> 270f
                    else -> 0f
                }
            }
        } catch (e: Exception) {
            0f
        }
        return if (rotation == 0f) bmp else Bitmap.createBitmap(bmp, 0, 0, bmp.width, bmp.height, Matrix().apply { postRotate(rotation) }, true)
    }

    fun pdfPageCount(context: Context, uri: Uri): Int =
        context.contentResolver.openFileDescriptor(uri, "r").use { fd ->
            PdfRenderer(fd!!).use { it.pageCount }
        }

    /** Renders one PDF page on white, [width] pixels wide (about 250 dpi for A4/Letter at 2100). */
    fun renderPdfPage(context: Context, uri: Uri, page: Int, width: Int = 2100): Bitmap =
        context.contentResolver.openFileDescriptor(uri, "r").use { fd ->
            PdfRenderer(fd!!).use { renderer ->
                renderer.openPage(page).use { p ->
                    val height = (width.toFloat() * p.height / p.width).roundToInt()
                    val bmp = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
                    Canvas(bmp).drawColor(Color.WHITE)
                    p.render(bmp, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                    bmp
                }
            }
        }

    fun crop(src: Bitmap, rect: Rect): Bitmap {
        val r = Rect(
            max(0, rect.left), max(0, rect.top),
            min(src.width, rect.right), min(src.height, rect.bottom),
        )
        return Bitmap.createBitmap(src, r.left, r.top, r.width(), r.height())
    }

    fun savePng(bmp: Bitmap, file: File) {
        file.outputStream().use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    fun saveJpeg(bmp: Bitmap, file: File) {
        file.outputStream().use { bmp.compress(Bitmap.CompressFormat.JPEG, 92, it) }
    }

    /** A smaller copy for showing on screen. */
    fun preview(bmp: Bitmap, maxSide: Int = 2048): Bitmap {
        val s = maxSide.toFloat() / max(bmp.width, bmp.height)
        if (s >= 1f) return bmp
        return Bitmap.createScaledBitmap(bmp, (bmp.width * s).roundToInt(), (bmp.height * s).roundToInt(), true)
    }

    fun loadFile(file: File): Bitmap? = BitmapFactory.decodeFile(file.absolutePath)

    /** Width and height of an image file without decoding it. */
    fun size(file: File): Pair<Int, Int> {
        val o = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(file.absolutePath, o)
        return o.outWidth to o.outHeight
    }

    /**
     * An image file decoded for showing on screen: at most [maxWidth] wide and [maxPixels]
     * in all, so a section joined from many pages (a very tall image) still fits in memory.
     */
    fun loadForDisplay(file: File, maxWidth: Int = 1600, maxPixels: Int = 12_000_000): Bitmap? {
        val (w, h) = size(file)
        if (w <= 0 || h <= 0) return null
        val s = displayScale(w, h, maxWidth, maxPixels)
        var sample = 1
        while (s * sample * 2 <= 1f) sample *= 2
        val bmp = BitmapFactory.decodeFile(file.absolutePath, BitmapFactory.Options().apply { inSampleSize = sample })
            ?: return null
        val tw = (w * s).roundToInt().coerceAtLeast(1)
        val th = (h * s).roundToInt().coerceAtLeast(1)
        if (bmp.width <= tw) return bmp
        return Bitmap.createScaledBitmap(bmp, tw, th, true).also { if (it !== bmp) bmp.recycle() }
    }

    /** A smaller copy of [bmp] for the screen, limited like [loadForDisplay]. */
    fun forDisplay(bmp: Bitmap, maxWidth: Int = 1600, maxPixels: Int = 12_000_000): Bitmap {
        val s = displayScale(bmp.width, bmp.height, maxWidth, maxPixels)
        if (s >= 1f) return bmp
        return Bitmap.createScaledBitmap(bmp, (bmp.width * s).roundToInt().coerceAtLeast(1), (bmp.height * s).roundToInt().coerceAtLeast(1), true)
    }
}

/** Scale (at most 1) that brings a [w] x [h] image to at most [maxWidth] wide and [maxPixels] in all. */
fun displayScale(w: Int, h: Int, maxWidth: Int, maxPixels: Int): Float {
    val byWidth = maxWidth.toFloat() / w
    val byArea = kotlin.math.sqrt(maxPixels.toDouble() / (w.toDouble() * h)).toFloat()
    return minOf(1f, byWidth, byArea)
}
