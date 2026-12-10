package com.cryptok.choirscanner.ml

import android.app.ActivityManager
import android.content.Context
import com.chaquo.python.Python

/** Keeps the app's memory in check on phones with little of it. */
object Memory {
    /** Phones under 4 GB, where ~1 GB kept after reading pushes Android to close the app. */
    fun isLow(context: Context): Boolean {
        val am = context.getSystemService(ActivityManager::class.java) ?: return false
        val info = ActivityManager.MemoryInfo().also { am.getMemoryInfo(it) }
        return am.isLowRamDevice || info.totalMem < 4L * 1024 * 1024 * 1024
    }

    /** Frees the loaded models and Python's leftover objects, unless a read is running. */
    fun freeModels() {
        if (!OrtBridge.unloadIfIdle()) return
        if (Python.isStarted()) runCatching { Python.getInstance().getModule("gc").callAttr("collect") }
    }
}
