package com.sanad.app.infrastructure.ocr

import android.content.Context
import android.graphics.Bitmap
import ai.onnxruntime.OrtEnvironment
import com.sanad.app.infrastructure.ocr.dayone.MobileOcr
import com.sanad.app.infrastructure.ocr.dayone.OnDeviceModels

/** A single active encoder/decoder pair across Latin, Arabic, dates and numbers. */
internal class OnDeviceDayOneRecognizer(context: Context, environment: OrtEnvironment) : AutoCloseable {
    private val models = OnDeviceModels(context, environment)
    private var route: String? = null
    private var reader: MobileOcr? = null

    fun recognize(bitmap: Bitmap, directory: String, deadlineMillis: Long = Long.MAX_VALUE,rawReading:((String,Float)->Unit)?=null): PpOcrResult {
        if(android.os.SystemClock.elapsedRealtime()>=deadlineMillis)return PpOcrResult("",0f,completed=false)
        val selected = directory.substringAfterLast('/')
        require(selected in setOf("latin", "arabic", "numeric", "date"))
        if (route != selected) {
            close()
            reader = MobileOcr(models, selected)
            route = selected
        }
        val result = checkNotNull(reader).read(bitmap,deadlineMillis)
        val confidence = result.getDouble("token_confidence").toFloat()
        rawReading?.invoke(result.getString("text"),confidence)
        return PpOcrResult(result.getString("text"), if (result.getJSONArray("warnings").length() == 0) confidence else minOf(.3f, confidence),
            completed=!result.getBoolean("generation_limit"))
    }

    override fun close() {
        try { reader?.close() } finally { reader = null; route = null }
    }
}
