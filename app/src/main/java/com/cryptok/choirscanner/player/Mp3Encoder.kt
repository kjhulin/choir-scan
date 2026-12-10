package com.cryptok.choirscanner.player

import java.io.File

/** JNI bindings to LAME's MP3 encoder (src/main/cpp/mp3_jni.c). One handle per file, one thread. */
object Mp3Encoder {
    init {
        System.loadLibrary("choirmp3")
    }

    @JvmStatic external fun nativeOpen(sampleRate: Int, channels: Int, kbps: Int): Long
    @JvmStatic external fun nativeEncode(h: Long, pcm: ShortArray, frames: Int, out: ByteArray): Int
    @JvmStatic external fun nativeFlush(h: Long, out: ByteArray): Int
    @JvmStatic external fun nativeClose(h: Long)
}

/** Writes 16-bit stereo audio as a constant-bitrate MP3 file. */
class Mp3Writer(file: File, rate: Int, private val channels: Int = 2, kbps: Int = 160) : PcmSink {
    private val h = Mp3Encoder.nativeOpen(rate, channels, kbps).also { require(it != 0L) { "Couldn't start the MP3 encoder" } }
    private val out = file.outputStream().buffered(1 shl 16)
    private var buf = ByteArray(0)

    override fun write(buf: ShortArray, frames: Int) {
        // LAME's worst case: 1.25 x samples + 7200 bytes
        val need = frames * 5 / 4 + 7200
        if (this.buf.size < need) this.buf = ByteArray(need)
        val n = Mp3Encoder.nativeEncode(h, buf, frames, this.buf)
        check(n >= 0) { "MP3 encoding failed ($n)" }
        out.write(this.buf, 0, n)
    }

    override fun close() {
        try {
            if (buf.size < 7200) buf = ByteArray(7200)
            val n = Mp3Encoder.nativeFlush(h, buf)
            if (n > 0) out.write(buf, 0, n)
        } finally {
            Mp3Encoder.nativeClose(h)
            out.close()
        }
    }
}

/** [SynthOut] on a TinySoundFont handle from [Tsf.nativeLoad]. */
class TsfOut(private val h: Long) : SynthOut {
    override fun preset(ch: Int, preset: Int) = Tsf.nativeChannelPreset(h, ch, preset)
    override fun volume(ch: Int, v: Float) = Tsf.nativeChannelVolume(h, ch, v)
    override fun noteOn(ch: Int, key: Int, vel: Float) = Tsf.nativeNoteOn(h, ch, key, vel)
    override fun noteOff(ch: Int, key: Int) = Tsf.nativeNoteOff(h, ch, key)
    override fun allOff() = Tsf.nativeAllOff(h)
    override fun render(buf: ShortArray, frames: Int) = Tsf.nativeRender(h, buf, frames)
}
