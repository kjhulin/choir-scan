package com.cryptok.choirscanner.player

/** JNI bindings to TinySoundFont (src/main/cpp). Call everything for one handle from one thread. */
object Tsf {
    init {
        System.loadLibrary("choirsynth")
    }

    @JvmStatic external fun nativeLoad(data: ByteArray, sampleRate: Int): Long
    @JvmStatic external fun nativeClose(h: Long)
    @JvmStatic external fun nativeChannelPreset(h: Long, ch: Int, presetIndex: Int)
    @JvmStatic external fun nativeChannelVolume(h: Long, ch: Int, v: Float)
    @JvmStatic external fun nativeChannelPan(h: Long, ch: Int, pan: Float)
    @JvmStatic external fun nativeNoteOn(h: Long, ch: Int, key: Int, vel: Float)
    @JvmStatic external fun nativeNoteOff(h: Long, ch: Int, key: Int)
    @JvmStatic external fun nativeAllOff(h: Long)
    @JvmStatic external fun nativeRender(h: Long, out: ShortArray, frames: Int)
    @JvmStatic external fun nativePresetCount(h: Long): Int
}
