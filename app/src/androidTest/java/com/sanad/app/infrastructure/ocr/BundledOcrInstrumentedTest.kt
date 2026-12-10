package com.sanad.app.infrastructure.ocr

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

/** Exercises all four readers directly from the APK, including offsets >2 GiB. */
class BundledOcrInstrumentedTest {
    @get:Rule val compose=createAndroidComposeRule<MainActivity>()

    @Test fun modelsAreBundledAndHomeHasNoModelOrHandwritingControls() {
        val instrumentation=InstrumentationRegistry.getInstrumentation()
        val context=instrumentation.targetContext
        assertFalse("Legacy imported models must be absent for this test",File(context.filesDir,"models/dayone").exists())
        for (label in listOf("Handwriting language","Langue manuscrite","Latin","العربية","Offline OCR models installed","Import offline OCR models","Modèles OCR hors ligne installés","Importer les modèles OCR hors ligne")) {
            compose.onNodeWithText(label).assertDoesNotExist()
        }
        val metadata=context.assets.open("models/dayone/weights_manifest.json").bufferedReader().use { JSONObject(it.readText()).getJSONObject("files") }
        val offsets=JSONObject()
        for (name in metadata.keys()) {
            context.assets.openFd("models/dayone/$name").use { descriptor ->
                assertTrue(descriptor.declaredLength==metadata.getJSONObject(name).getLong("bytes"))
                offsets.put(name,descriptor.startOffset)
            }
        }
        assertTrue("Large asset offsets must be exercised",offsets.getLong("date/encoder.onnx")>Int.MAX_VALUE)
        val reads=JSONArray()
        OnDeviceDayOneRecognizer(context,OrtEnvironment.getEnvironment()).use { reader ->
            for (route in listOf("latin","arabic","numeric","date")) {
                val bitmap=instrumentation.context.assets.open("bundled_ocr/$route.png").use(BitmapFactory::decodeStream)
                val result=try { reader.recognize(bitmap,"models/dayone/$route") } finally { bitmap.recycle() }
                assertTrue("$route reader failed to generate text",result.text.isNotBlank())
                reads.put(JSONObject().put("route",route).put("text",result.text).put("confidence",result.confidence))
            }
        }
        File(context.filesDir,"bundled_ocr_validation.json").writeText(JSONObject().put("models_loaded_from_apk",true).put("legacy_import_directory_absent",true).put("manual_handwriting_controls_absent",true).put("model_import_controls_absent",true).put("asset_offsets",offsets).put("reads",reads).toString(2))
    }
}
