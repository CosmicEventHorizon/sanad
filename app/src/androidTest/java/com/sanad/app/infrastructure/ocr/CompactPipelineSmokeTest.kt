package com.sanad.app.infrastructure.ocr

import android.net.Uri
import androidx.test.platform.app.InstrumentationRegistry
import com.sanad.runtime.OtaAssets
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.io.File

/** Actual native production pipeline with a form whose configured reader is compact. */
class CompactPipelineSmokeTest {
    @Test fun canonicalNeonateFormRunsDetectionCheckboxesAndOcr(): Unit = runBlocking {
        val instrumentation=InstrumentationRegistry.getInstrumentation();val context=instrumentation.targetContext
        val image=File(context.cacheDir,"schema-compact-neonate.png")
        instrumentation.context.assets.open("dayone/NeonateEarlyPN.png").use { input -> image.outputStream().use { input.copyTo(it) } }
        val definitions=OtaAssets(context).open("forms/NeonateEarlyPN/template.json").bufferedReader().use { JSONObject(it.readText()) }.getJSONArray("sections").getJSONObject(0).getJSONArray("fields")
        val fields=OnDeviceFormProcessingService(context).use { it.process(Uri.fromFile(image).toString(),"NeonateEarlyPN") }
        assertEquals(definitions.length(),fields.size)
        assertEquals((0 until definitions.length()).map { definitions.getJSONObject(it).getString("id") },fields.map { it.key })
        assertTrue("Native OCR produced no valid numeric crop",fields.any { it.key in listOf("age_days","weight_g","temperature_c","length_cm","head_circumference_cm") && it.value.isNotBlank() && it.confidence>.3f })
        assertTrue(fields.any { it.value=="true" || it.value=="false" })
        assertEquals("",fields.single { it.key=="advice_given" }.value)
        image.delete()
        Unit
    }
}
