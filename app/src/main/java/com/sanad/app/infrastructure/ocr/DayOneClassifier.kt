package com.sanad.app.infrastructure.ocr

import android.content.Context
import android.graphics.Bitmap
import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import com.sanad.app.infrastructure.ocr.dayone.MobileImages
import kotlin.math.exp

internal class DayOneClassifier(context: Context, private val environment: OrtEnvironment, name: String, private val size: Int) : AutoCloseable {
    private val session = AssetOnnxSessionLoader(context, environment).load("models/dayone/$name.onnx")
    fun predict(bitmap: Bitmap): Pair<Int, Float> {
        val probabilities = predictScores(bitmap)
        val index = probabilities.indices.maxBy { probabilities[it] }
        return index to probabilities[index]
    }
    fun predictScores(bitmap: Bitmap): FloatArray {
        val input = MobileImages.fitAntialiased(bitmap, size, size, android.graphics.Color.WHITE)
        val pixels = MobileImages.tensor(input, size, size, doubleArrayOf(.485,.456,.406), doubleArrayOf(.229,.224,.225))
        if (input !== bitmap) input.recycle()
        OnnxTensor.createTensor(environment, pixels, longArrayOf(1,3,size.toLong(),size.toLong())).use { tensor ->
            session.run(mapOf(session.inputNames.first() to tensor)).use { result ->
                val buffer = (result[0] as OnnxTensor).floatBuffer
                val values = FloatArray(buffer.remaining()).also(buffer::get)
                val best = values.indices.maxBy { values[it] }
                val denominator = values.sumOf { exp((it-values[best]).toDouble()) }
                return FloatArray(values.size) { (exp((values[it]-values[best]).toDouble())/denominator).toFloat() }
            }
        }
    }
    override fun close() = session.close()
}
