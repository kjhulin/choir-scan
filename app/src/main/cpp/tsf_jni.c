// JNI wrapper around TinySoundFont (MIT, tsf.h) for the practice player.
// All calls for one synth must come from the player's audio thread.
#include <jni.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#define TSF_IMPLEMENTATION
#include "tsf.h"

#define FN(name) Java_com_cryptok_choirscanner_player_Tsf_##name

JNIEXPORT jlong JNICALL FN(nativeLoad)(JNIEnv* env, jclass cls, jbyteArray data, jint sampleRate) {
    jsize len = (*env)->GetArrayLength(env, data);
    jbyte* bytes = (*env)->GetByteArrayElements(env, data, NULL);
    tsf* f = tsf_load_memory(bytes, (int)len);
    (*env)->ReleaseByteArrayElements(env, data, bytes, JNI_ABORT);
    if (!f) return 0;
    tsf_set_output(f, TSF_STEREO_INTERLEAVED, sampleRate, -6.0f);
    tsf_set_max_voices(f, 64);
    return (jlong)(intptr_t)f;
}

JNIEXPORT void JNICALL FN(nativeClose)(JNIEnv* env, jclass cls, jlong h) {
    if (h) tsf_close((tsf*)(intptr_t)h);
}

JNIEXPORT void JNICALL FN(nativeChannelPreset)(JNIEnv* env, jclass cls, jlong h, jint ch, jint presetIndex) {
    tsf_channel_set_presetindex((tsf*)(intptr_t)h, ch, presetIndex);
}

JNIEXPORT void JNICALL FN(nativeChannelVolume)(JNIEnv* env, jclass cls, jlong h, jint ch, jfloat v) {
    tsf_channel_set_volume((tsf*)(intptr_t)h, ch, v);
}

JNIEXPORT void JNICALL FN(nativeChannelPan)(JNIEnv* env, jclass cls, jlong h, jint ch, jfloat pan) {
    tsf_channel_set_pan((tsf*)(intptr_t)h, ch, pan);
}

JNIEXPORT void JNICALL FN(nativeNoteOn)(JNIEnv* env, jclass cls, jlong h, jint ch, jint key, jfloat vel) {
    tsf_channel_note_on((tsf*)(intptr_t)h, ch, key, vel);
}

JNIEXPORT void JNICALL FN(nativeNoteOff)(JNIEnv* env, jclass cls, jlong h, jint ch, jint key) {
    tsf_channel_note_off((tsf*)(intptr_t)h, ch, key);
}

JNIEXPORT void JNICALL FN(nativeAllOff)(JNIEnv* env, jclass cls, jlong h) {
    tsf* f = (tsf*)(intptr_t)h;
    for (int ch = 0; ch < 16; ch++) tsf_channel_sounds_off_all(f, ch);
}

JNIEXPORT void JNICALL FN(nativeRender)(JNIEnv* env, jclass cls, jlong h, jshortArray out, jint frames) {
    jshort* buf = (*env)->GetShortArrayElements(env, out, NULL);
    tsf_render_short((tsf*)(intptr_t)h, buf, frames, 0);
    (*env)->ReleaseShortArrayElements(env, out, buf, 0);
}

JNIEXPORT jint JNICALL FN(nativePresetCount)(JNIEnv* env, jclass cls, jlong h) {
    return tsf_get_presetcount((tsf*)(intptr_t)h);
}
