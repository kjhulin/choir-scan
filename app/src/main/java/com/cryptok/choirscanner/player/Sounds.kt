package com.cryptok.choirscanner.player

/** Instruments in the bundled SoundFont (assets/soundfont/instruments.sf2), by preset index. */
enum class Instrument(val label: String, val preset: Int) {
    Piano("Piano", 0),
    Organ("Organ", 3),
    Strings("Strings", 7),
    Flute("Flute", 11),
}

/** How loud a voice plays. Lyrics are never sung: every voice is an instrument. */
enum class Level(val label: String, val volume: Float) {
    Loud("Loud", 1.0f),
    Soft("Soft", 0.3f),
    Off("Off", 0f),
}

/** Piano and organ parts keep their own sound; the sound setting changes the sung parts. */
fun voicePreset(voice: Voice, sung: Instrument): Int = when (voice.keyboard) {
    "Piano" -> Instrument.Piano.preset
    "Organ" -> Instrument.Organ.preset
    else -> sung.preset
}
