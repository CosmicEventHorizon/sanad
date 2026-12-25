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

data class PpOcrResult(val text: String, val confidence: Float, val unconstrainedText: String? = null, val completed: Boolean = true)

/** Offline PP-OCRv6 recognition with PaddleOCR-compatible resize, normalization, and CTC decoding. */
class OnDevicePpOcrRecognizer(
    private val context: Context,
    private val environment: OrtEnvironment,
) : AutoCloseable {
    private val sessions = mutableMapOf<String, OrtSession>()
    private val dictionaries = mutableMapOf<String, List<String>>()
    private val sessionLoader = AssetOnnxSessionLoader(context, environment)
    private val inputProfiles = mutableMapOf<String, InputProfile>()
    private var latinDecoder: LatinCtcDecoder? = null
    private val pathDecoder=LatinCtcDecoder(null)

    private data class InputProfile(val height: Int, val width: Int, val stretch: Boolean, val deskew: Boolean, val useOpenCv: Boolean, val protectCenter: Double, val dynamicWidth: Boolean, val minimumWidth: Int, val paddingValue: Float, val inkView: Boolean)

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
            },metadata?.optBoolean("dynamic_width",false) ?: false,
            metadata?.optInt("minimum_width",8) ?: 8,metadata?.optDouble("padding_value",0.0)?.toFloat() ?: 0f,metadata?.optString("preprocessing")=="pylaia_ink")
    }

    fun recognize(bitmap: Bitmap, modelDirectory: String, numericAlphabet: String? = null, validNumeric: ((String)->Boolean)? = null, useLatinPrior: Boolean=false,useNumericBeam: Boolean=false,horizontalScale: Double=1.0,diagnosticView:((Bitmap)->Unit)?=null,fieldGrammar:CtcFieldGrammar?=null,
                  diagnosticOutput:((FloatArray,Int,List<String>,PpOcrResult)->Unit)?=null,
                  rawReading:((String,String,Float)->Unit)?=null): PpOcrResult {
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
        val actualWidth=if(profile.dynamicWidth)min(profile.width,maxOf(profile.minimumWidth,ceil(profile.height*bitmap.width.toDouble()*horizontalScale/bitmap.height/32).toInt()*32)) else profile.width
        val view=if(profile.inkView)PylaiaCropPreprocessor.prepare(bitmap) else bitmap
        val pixels=try {
            diagnosticView?.invoke(view)
            if (profile.useOpenCv) OcrCropPreprocessor.prepare(view, profile.height, actualWidth, profile.stretch, profile.deskew, profile.protectCenter,horizontalScale,profile.paddingValue)
            else preprocess(view)
        } finally { if(view!==bitmap)view.recycle() }
        OnnxTensor.createTensor(
            environment,
            FloatBuffer.wrap(pixels),
            longArrayOf(1, CHANNELS.toLong(), profile.height.toLong(), actualWidth.toLong()),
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
                val raw=PpOcrResult(
                    text = if (FormOcrConfig.isArabicDirectory(modelDirectory)) ArabicCtcDecoding.logicalOrder(decoded) else decoded,
                    confidence = OcrReaderRouting.confidenceForText(decoded,
                        if (emitted == 0) 0f else (confidenceSum / emitted).coerceIn(0f, 1f)),
                )
                val logical:(String)->String=if(FormOcrConfig.isArabicDirectory(modelDirectory))ArabicCtcDecoding::logicalOrder else { text->text }
                // Capture the greedy sequence before grammar/beam decoding or field cleanup.
                rawReading?.invoke(text.toString(),raw.text,if(emitted==0)0f else confidenceSum/emitted)
                diagnosticOutput?.invoke(values,timeSteps,dictionary,raw)
                if(fieldGrammar!=null && !fieldGrammar.plausible(raw.text)) {
                    return FieldCtcDecoder.alternative(raw,values,timeSteps,dictionary,fieldGrammar,logical) ?: raw
                }
                if(useLatinPrior && modelDirectory in setOf(FormOcrConfig.FAST_LATIN_DIRECTORY,FormOcrConfig.LATIN_HANDWRITING_DIRECTORY)) {
                    val decoder=latinDecoder ?: OtaAssets(context).open("${FormOcrConfig.FAST_LATIN_DIRECTORY}/character_prior.json").bufferedReader().use { LatinCtcDecoder(JSONObject(it.readText())) }.also { latinDecoder=it }
                    return decoder.decode(values,timeSteps,dictionary,raw)
                }
                val initial=if(useNumericBeam)pathDecoder.decode(values,timeSteps,dictionary,raw,weight=0.0,preserveNumbers=false,transform=logical) else raw
                if(fieldGrammar!=null)return if(fieldGrammar.plausible(initial.text))initial else raw
                return if(numericAlphabet!=null && validNumeric!=null)
                    NumericCtcConstraint.alternative(initial,values,timeSteps,dictionary,numericAlphabet,transform=logical,valid=validNumeric) ?: initial
                    else initial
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
        latinDecoder=null
    }

    private companion object {
        const val CHANNELS = 3
        const val IMAGE_HEIGHT = 48
        const val IMAGE_WIDTH = 320
        const val CTC_BLANK = ""
    }
}
