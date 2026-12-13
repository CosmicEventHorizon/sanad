package com.sanad.app.infrastructure.ocr

import android.net.Uri
import android.os.Debug
import android.os.SystemClock
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.text.Normalizer

/** Real Android engine check using the models embedded in the application APK. */
class AllFormsPipelineInstrumentedTest {
    @Test fun allEightFormsUseProductionServices() = runBlocking {
        validateExamples("dayone", "dayone_device_validation.json")
    }

    @Test fun allEightArabicFormsUseProductionServices() = runBlocking {
        validateExamples("dayone_arabic", "dayone_arabic_device_validation.json")
    }

    private suspend fun validateExamples(fixtureDirectory: String, reportName: String) {
        val instrumentation=InstrumentationRegistry.getInstrumentation()
        val context=instrumentation.targetContext
        val fixtures=instrumentation.context.assets
        val examples=fixtures.open("$fixtureDirectory/examples.json").bufferedReader().use { JSONArray(it.readText()) }
        assertEquals(8,examples.length())
        assertTrue(com.sanad.runtime.OtaAssets(context).file("models/dayone/latin/encoder.onnx")!!.length()>0)
        val reports=JSONArray()
        for (index in 0 until examples.length()) {
            val sample=examples.getJSONObject(index)
            android.util.Log.i("SanadDeviceValidation", "Starting ${index+1}/8: ${sample.getString("form_id")}")
            val image=File(context.cacheDir,sample.getString("image"))
            fixtures.open("$fixtureDirectory/"+sample.getString("image")).use { input -> image.outputStream().use { input.copyTo(it) } }
            val uri=Uri.fromFile(image).toString();val started=SystemClock.elapsedRealtime()
            val form=OnDeviceFormClassificationService(context).classify(uri)
            assertEquals("Wrong form classification",sample.getString("form_id"),form)
            val fields=OnDeviceFormProcessingService(context).use { it.process(uri,form) }
            assertEquals(sample.getInt("field_count"),fields.size)
            val actual=JSONObject();fields.forEach { actual.put(it.key,it.value) }
            val expected=sample.getJSONObject("expected")
            val comparisons=JSONArray()
            for (key in expected.keys()) {
                val value=expected.opt(key)
                val wanted=when(value) { JSONObject.NULL -> ""; is JSONArray -> (0 until value.length()).map { value.getString(it) }.sorted().joinToString(","); else -> value?.toString().orEmpty() }
                val observed=actual.optString(key)
                val equal=if (value is JSONArray) wanted.split(',').map(::normalize).filter(String::isNotEmpty).toSet()==observed.split(',').map(::normalize).filter(String::isNotEmpty).toSet() else normalize(wanted)==normalize(observed)
                comparisons.put(JSONObject().put("field",key).put("expected",value).put("actual",observed).put("normalized_equal",equal))
            }
            val elapsed=SystemClock.elapsedRealtime()-started
            reports.put(JSONObject().put("form_id",form).put("elapsed_ms",elapsed).put("under_40_seconds",elapsed<40_000)
                .put("profile",FormOcrConfig.profile(form).name).put("arabic_model",FormOcrConfig.arabicModel(form).name)
                .put("process_pss_kib_after_page",Debug.getPss()).put("fields",comparisons))
            File(context.filesDir,reportName).writeText(JSONObject().put("pages",reports).put("complete",false).toString(2))
            android.util.Log.i("SanadDeviceValidation", "Completed ${index+1}/8: $form")
            image.delete()
        }
        File(context.filesDir,reportName).writeText(JSONObject().put("pages",reports).put("complete",true)
            .put("device_model",android.os.Build.MODEL).put("fixture_directory",fixtureDirectory)
            .put("note","Native Android services; identify physical device versus emulator before interpreting timings. Memory after a page is not the peak.").toString(2))
    }

    private fun normalize(value: String)=Normalizer.normalize(value,Normalizer.Form.NFKD).lowercase().filter { it.isLetterOrDigit() }
}
