package com.sanad.app.infrastructure.ocr

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Matrix
import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import java.nio.FloatBuffer
import kotlin.math.roundToInt

/** PP-LCNet document orientation. Its session is released before label detection. */
internal class OnDeviceDocumentOrientation(
    private val context: Context,
    private val environment: OrtEnvironment,
) {
    fun correct(source: Bitmap): Bitmap {
        val scale = 256.0 / minOf(source.width, source.height)
        val scaled = Bitmap.createScaledBitmap(
            source, (source.width * scale).roundToInt(), (source.height * scale).roundToInt(), true,
        )
        val pixels = IntArray(224 * 224)
        scaled.getPixels(pixels, 0, 224, (scaled.width - 224) / 2, (scaled.height - 224) / 2, 224, 224)
        if (scaled !== source) scaled.recycle()
        val data = FloatArray(3 * pixels.size)
        val means = floatArrayOf(0.485f, 0.456f, 0.406f)
        val stds = floatArrayOf(0.229f, 0.224f, 0.225f)
        for (i in pixels.indices) {
            data[i] = (Color.red(pixels[i]) / 255f - means[0]) / stds[0]
            data[pixels.size + i] = (Color.green(pixels[i]) / 255f - means[1]) / stds[1]
            data[2 * pixels.size + i] = (Color.blue(pixels[i]) / 255f - means[2]) / stds[2]
        }
        val quarterTurns = AssetOnnxSessionLoader(context, environment)
            .load("models/document_orientation.onnx").use { session ->
                OnnxTensor.createTensor(environment, FloatBuffer.wrap(data), longArrayOf(1, 3, 224, 224)).use { input ->
                    session.run(mapOf(session.inputNames.first() to input)).use { result ->
                        val values = (result[0] as OnnxTensor).floatBuffer
                        val scores = FloatArray(values.remaining()).also(values::get)
                        require(scores.size == 4) { "Unexpected document-orientation output" }
                        scores.indices.maxBy { scores[it] }
                    }
                }
            }
        if (quarterTurns == 0) return source
        // Model reports clockwise input angle. Android Matrix uses clockwise
        // positive rotation; apply its inverse to make the document upright.
        val matrix = Matrix().apply { postRotate(-90f * quarterTurns) }
        return Bitmap.createBitmap(source, 0, 0, source.width, source.height, matrix, true)
    }
}
