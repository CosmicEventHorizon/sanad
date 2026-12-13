package com.sanad.app.infrastructure.ocr

import com.sanad.runtime.OtaAssets
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Color
import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import ai.onnxruntime.TensorInfo
import org.json.JSONObject
import java.io.IOException
import java.nio.FloatBuffer
import kotlin.math.ceil
import kotlin.math.min

data class PpOcrResult(val text: String, val confidence: Float)

/** Offline PP-OCRv6 recognition with PaddleOCR-compatible resize, normalization, and CTC decoding. */
class OnDevicePpOcrRecognizer(
    private val context: Context,
    private val environment: OrtEnvironment,
) : AutoCloseable {
    private val sessions = mutableMapOf<String, OrtSession>()
    private val dictionaries = mutableMapOf<String, List<String>>()
    private val sessionLoader = AssetOnnxSessionLoader(context, environment)
    private val inputProfiles = mutableMapOf<String, InputProfile>()

    private data class InputProfile(val height: Int, val width: Int, val stretch: Boolean, val deskew: Boolean, val useOpenCv: Boolean, val protectCenter: Double)

    private fun inputProfile(directory: String, session: OrtSession): InputProfile {
        val shape = (session.inputInfo.values.first().info as TensorInfo).shape
        val height = shape[2].takeIf { it > 0 }?.toInt() ?: IMAGE_HEIGHT
        val width = shape[3].takeIf { it > 0 }?.toInt() ?: (IMAGE_WIDTH * height / IMAGE_HEIGHT)
        val metadata = try {
            OtaAssets(context).open("$directory/input_configuration.json").bufferedReader().use { JSONObject(it.readText()) }
        } catch (_: IOException) { null }
        val inputHeight = metadata?.optInt("height", height) ?: height
        val inputWidth = metadata?.optInt("width", width) ?: width
        require(inputHeight > 0 && inputWidth > 0) { "Invalid OCR input dimensions" }
        return InputProfile(inputHeight, inputWidth, metadata?.optString("resize_mode") == "stretch",
            metadata?.optString("preprocessing") in setOf("deskew", "protected_deskew", "detector_deskew"),
            metadata != null || height != IMAGE_HEIGHT || width != IMAGE_WIDTH,
            when (metadata?.optString("preprocessing")) {
                "protected_deskew" -> .8
                "detector_deskew" -> .6
                else -> 0.0
            })
    }

    fun recognize(bitmap: Bitmap, modelDirectory: String): PpOcrResult {
        val session = sessions.getOrPut(modelDirectory) {
            sessionLoader.load("$modelDirectory/recognizer.onnx")
        }
        val dictionary = dictionaries.getOrPut(modelDirectory) {
            // PaddleOCR adds the CTC blank at index 0 and a space after the file's characters.
            listOf(CTC_BLANK) + OtaAssets(context).open("$modelDirectory/ppocrv6_dict.txt")
                .bufferedReader(Charsets.UTF_8)
                .use { it.readLines() } + " "
        }
        val profile = inputProfiles.getOrPut(modelDirectory) { inputProfile(modelDirectory, session) }
        val pixels = if (profile.useOpenCv) {
            OcrCropPreprocessor.prepare(bitmap, profile.height, profile.width, profile.stretch, profile.deskew, profile.protectCenter)
        } else preprocess(bitmap)
        OnnxTensor.createTensor(
            environment,
            FloatBuffer.wrap(pixels),
            longArrayOf(1, CHANNELS.toLong(), profile.height.toLong(), profile.width.toLong()),
        ).use { input ->
            session.run(mapOf(session.inputNames.first() to input)).use { result ->
                val output = result[0] as OnnxTensor
                val shape = output.info.shape
                require(shape.size == 3 && shape[0] == 1L) { "Unexpected PP-OCR output shape" }
                val classCount = shape[2].toInt()
                require(classCount == dictionary.size) {
                    "PP-OCR dictionary has ${dictionary.size} classes, model emits $classCount"
                }
                val values = output.floatBuffer.let { buffer ->
                    FloatArray(buffer.remaining()).also(buffer::get)
                }
                val timeSteps = shape[1].toInt()
                val text = StringBuilder()
                var confidenceSum = 0f
                var emitted = 0
                var previous = -1
                for (timeStep in 0 until timeSteps) {
                    val offset = timeStep * classCount
                    var bestIndex = 0
                    var bestProbability = values[offset]
                    for (classIndex in 1 until classCount) {
                        val probability = values[offset + classIndex]
                        if (probability > bestProbability) {
                            bestProbability = probability
                            bestIndex = classIndex
                        }
                    }
                    if (bestIndex != 0 && bestIndex != previous) {
                        text.append(dictionary[bestIndex])
                        confidenceSum += bestProbability
                        emitted++
                    }
                    previous = bestIndex
                }
                val decoded = text.toString().trim()
                return PpOcrResult(
                    text = if (FormOcrConfig.isArabicDirectory(modelDirectory)) ArabicCtcDecoding.logicalOrder(decoded) else decoded,
                    confidence = OcrReaderRouting.confidenceForText(decoded,
                        if (emitted == 0) 0f else (confidenceSum / emitted).coerceIn(0f, 1f)),
                )
            }
        }
    }

    private fun preprocess(source: Bitmap): FloatArray {
        val resizedWidth = min(IMAGE_WIDTH, ceil(IMAGE_HEIGHT * source.width.toDouble() / source.height).toInt())
            .coerceAtLeast(1)
        val resized = Bitmap.createScaledBitmap(source, resizedWidth, IMAGE_HEIGHT, true)
        val sourcePixels = IntArray(resizedWidth * IMAGE_HEIGHT)
        resized.getPixels(sourcePixels, 0, resizedWidth, 0, 0, resizedWidth, IMAGE_HEIGHT)
        if (resized !== source) resized.recycle()
        val planeSize = IMAGE_HEIGHT * IMAGE_WIDTH
        val result = FloatArray(CHANNELS * planeSize)
        for (y in 0 until IMAGE_HEIGHT) {
            for (x in 0 until resizedWidth) {
                val pixel = sourcePixels[y * resizedWidth + x]
                val target = y * IMAGE_WIDTH + x
                // DecodeImage(img_mode=BGR) followed by CHW / 255, subtract .5, divide .5.
                result[target] = Color.blue(pixel) / 127.5f - 1f
                result[planeSize + target] = Color.green(pixel) / 127.5f - 1f
                result[planeSize * 2 + target] = Color.red(pixel) / 127.5f - 1f
            }
        }
        return result
    }

    override fun close() {
        sessions.values.forEach(OrtSession::close)
        sessions.clear()
        dictionaries.clear()
        inputProfiles.clear()
    }

    private companion object {
        const val CHANNELS = 3
        const val IMAGE_HEIGHT = 48
        const val IMAGE_WIDTH = 320
        const val CTC_BLANK = ""
    }
}
