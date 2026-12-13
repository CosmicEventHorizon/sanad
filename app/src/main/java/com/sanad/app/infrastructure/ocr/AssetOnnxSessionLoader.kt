package com.sanad.app.infrastructure.ocr

import android.content.Context
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import com.sanad.runtime.OtaAssets

/** Read verified downloaded models directly from file, with no APK/cache copies. */
internal class AssetOnnxSessionLoader(private val context: Context, private val environment: OrtEnvironment) {
    fun load(assetPath: String): OrtSession {
        val file = OtaAssets(context).file(assetPath) ?: error("Required OTA model is missing: $assetPath")
        return sessionOptions().use { environment.createSession(file.absolutePath, it) }
    }
    private fun sessionOptions() = OrtSession.SessionOptions().apply {
        setIntraOpNumThreads(2)
        setInterOpNumThreads(1)
        setExecutionMode(OrtSession.SessionOptions.ExecutionMode.SEQUENTIAL)
        setOptimizationLevel(OrtSession.SessionOptions.OptLevel.BASIC_OPT)
        setCPUArenaAllocator(false)
        setMemoryPatternOptimization(false)
    }
}
