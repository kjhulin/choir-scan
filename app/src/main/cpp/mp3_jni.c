// JNI wrapper around LAME's MP3 encoder (libmp3lame 3.100, LGPL, unmodified in lame/)
// for exporting practice tracks. One encoder per export, used from one thread.
#include <jni.h>
#include <stdint.h>
#include "lame.h"

#define FN(name) Java_com_cryptok_choirscanner_player_Mp3Encoder_##name

JNIEXPORT jlong JNICALL FN(nativeOpen)(JNIEnv* env, jclass cls, jint sampleRate, jint channels, jint kbps) {
    lame_global_flags* gf = lame_init();
    if (!gf) return 0;
    lame_set_in_samplerate(gf, sampleRate);
    lame_set_out_samplerate(gf, sampleRate);
    lame_set_num_channels(gf, channels);
    lame_set_mode(gf, channels == 1 ? MONO : JOINT_STEREO);
    lame_set_brate(gf, kbps);
    lame_set_VBR(gf, vbr_off);
    lame_set_quality(gf, 5);
    lame_set_write_id3tag_automatic(gf, 0);
    if (lame_init_params(gf) < 0) {
        lame_close(gf);
        return 0;
    }
    return (jlong)(intptr_t)gf;
}

// Encodes interleaved 16-bit frames; returns the number of MP3 bytes written to out, or < 0 on error.
JNIEXPORT jint JNICALL FN(nativeEncode)(JNIEnv* env, jclass cls, jlong h, jshortArray pcm, jint frames, jbyteArray out) {
    lame_global_flags* gf = (lame_global_flags*)(intptr_t)h;
    jshort* in = (*env)->GetShortArrayElements(env, pcm, NULL);
    jbyte* buf = (*env)->GetByteArrayElements(env, out, NULL);
    jsize cap = (*env)->GetArrayLength(env, out);
    int n = lame_get_num_channels(gf) == 1
        ? lame_encode_buffer(gf, in, in, frames, (unsigned char*)buf, cap)
        : lame_encode_buffer_interleaved(gf, in, frames, (unsigned char*)buf, cap);
    (*env)->ReleaseByteArrayElements(env, out, buf, 0);
    (*env)->ReleaseShortArrayElements(env, pcm, in, JNI_ABORT);
    return n;
}

// Writes the last frames; returns the byte count.
JNIEXPORT jint JNICALL FN(nativeFlush)(JNIEnv* env, jclass cls, jlong h, jbyteArray out) {
    jbyte* buf = (*env)->GetByteArrayElements(env, out, NULL);
    jsize cap = (*env)->GetArrayLength(env, out);
    int n = lame_encode_flush((lame_global_flags*)(intptr_t)h, (unsigned char*)buf, cap);
    (*env)->ReleaseByteArrayElements(env, out, buf, 0);
    return n;
}

JNIEXPORT void JNICALL FN(nativeClose)(JNIEnv* env, jclass cls, jlong h) {
    if (h) lame_close((lame_global_flags*)(intptr_t)h);
}
