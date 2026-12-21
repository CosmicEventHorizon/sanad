package com.sanad.app.infrastructure.ocr

import android.graphics.BitmapFactory
import androidx.test.platform.app.InstrumentationRegistry
import ai.onnxruntime.OrtEnvironment
import com.sanad.app.infrastructure.ocr.dayone.MobileGrammar
import com.sanad.app.infrastructure.persistence.repository.FieldValues
import com.sanad.runtime.OtaAssets
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

/** Native reader + canonical grammar, using an actual saved production-pipeline crop.
 * This does not rerun page detection or measure full-page OCR accuracy/latency.
 */
class CompactReaderInstrumentedTest {
    @Test fun pipelineWeightCropParsesToCanonicalNumericColumn() {
        val instrumentation=InstrumentationRegistry.getInstrumentation();val context=instrumentation.targetContext
        // Archived pipeline: all_forms_release / early_postnatal_newborn /
        // dossiers_specimen_10_patientes-06 / crops / 03_weight_g.png. Written value: 3485 g.
        val crop=instrumentation.context.assets.open("schema/NeonateEarlyPN_weight_g.png").use(BitmapFactory::decodeStream)
        val reader=FormOcrConfig.reader("NeonateEarlyPN","numeric","models/dayone/numeric")
        assertEquals(FormOcrConfig.Engine.PP_OCR,reader.engine)
        val result=try { OnDevicePpOcrRecognizer(context,OrtEnvironment.getEnvironment()).use { it.recognize(crop,reader.directory) } } finally { crop.recycle() }
        assertTrue(result.text.isNotBlank());assertTrue(result.confidence>0f)
        val configuration=OtaAssets(context).open("forms/NeonateEarlyPN/grammar.json").bufferedReader().use { JSONObject(it.readText()) }
        val parsed=MobileGrammar(configuration).parse("weight_g",result.text,result.confidence.toDouble())
        assertEquals(3485.0,parsed.getDouble("value"),0.0)
        assertEquals(3485.0,FieldValues(mapOf("weight_g" to parsed.get("value").toString())).decimal("weight_g")!!,0.0)
    }
}
