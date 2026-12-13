package com.sanad.app.infrastructure.ocr

import com.sanad.runtime.OtaAssets
import android.graphics.BitmapFactory
import ai.onnxruntime.OrtEnvironment
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.test.platform.app.InstrumentationRegistry
import com.sanad.app.MainActivity
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import java.io.File

/** Exercises all downloaded readers through production OTA file resolution. */
class BundledOcrInstrumentedTest {
    @get:Rule val compose=createAndroidComposeRule<MainActivity>()

    @Test fun compactReadersLoadFromOtaWithMatchingDictionaries() {
        val instrumentation=InstrumentationRegistry.getInstrumentation()
        val context=instrumentation.targetContext
        val reads=JSONArray()
        OnDevicePpOcrRecognizer(context,OrtEnvironment.getEnvironment()).use { reader ->
            for ((language,directory) in listOf("latin" to FormOcrConfig.FAST_LATIN_DIRECTORY,
                "arabic" to FormOcrConfig.FAST_ARABIC_DIRECTORY,"arabic" to FormOcrConfig.HANDWRITING_ARABIC_DIRECTORY,
                "arabic" to FormOcrConfig.NUMERIC_ARABIC_DIRECTORY)) {
                assertTrue(OtaAssets(context).file("$directory/recognizer.onnx")!!.length() in 1..12_000_000)
                val bitmap=instrumentation.context.assets.open("bundled_ocr/$language.png").use(BitmapFactory::decodeStream)
                val started=android.os.SystemClock.elapsedRealtime()
                val result=try { reader.recognize(bitmap,directory) } finally { bitmap.recycle() }
                assertTrue("$language compact reader produced no text",result.text.isNotBlank())
                reads.put(JSONObject().put("reader",directory).put("text",result.text).put("confidence",result.confidence)
                    .put("elapsed_ms",android.os.SystemClock.elapsedRealtime()-started))
                reader.close()
            }
        }
        File(context.filesDir,"compact_ocr_validation.json").writeText(JSONObject().put("reads",reads).toString(2))
    }

    @Test fun modelsAreDownloadedAndHomeHasNoModelOrHandwritingControls() {
        val instrumentation=InstrumentationRegistry.getInstrumentation()
        val context=instrumentation.targetContext
        assertFalse("Legacy imported models must be absent for this test",File(context.filesDir,"models/dayone").exists())
        for (label in listOf("Handwriting language","Langue manuscrite","Latin","العربية","Offline OCR models installed","Import offline OCR models","Modèles OCR hors ligne installés","Importer les modèles OCR hors ligne")) {
            compose.onNodeWithText(label).assertDoesNotExist()
        }
        val metadata=OtaAssets(context).open("models/dayone/weights_manifest.json").bufferedReader().use { JSONObject(it.readText()).getJSONObject("files") }
        val sizes=JSONObject()
        for (name in metadata.keys()) {
            val file=OtaAssets(context).file("models/dayone/$name")!!
            assertTrue(file.length()==metadata.getJSONObject(name).getLong("bytes"))
            sizes.put(name,file.length())
        }
        val reads=JSONArray()
        OnDeviceDayOneRecognizer(context,OrtEnvironment.getEnvironment()).use { reader ->
            for (route in listOf("latin","arabic","numeric","date")) {
                val bitmap=instrumentation.context.assets.open("bundled_ocr/$route.png").use(BitmapFactory::decodeStream)
                val result=try { reader.recognize(bitmap,"models/dayone/$route") } finally { bitmap.recycle() }
                assertTrue("$route reader failed to generate text",result.text.isNotBlank())
                reads.put(JSONObject().put("route",route).put("text",result.text).put("confidence",result.confidence))
            }
        }
        File(context.filesDir,"bundled_ocr_validation.json").writeText(JSONObject().put("models_loaded_from_ota",true).put("legacy_import_directory_absent",true).put("manual_handwriting_controls_absent",true).put("model_import_controls_absent",true).put("downloaded_sizes",sizes).put("reads",reads).toString(2))
    }
}
