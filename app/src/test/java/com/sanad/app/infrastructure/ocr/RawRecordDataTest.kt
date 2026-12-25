package com.sanad.app.infrastructure.ocr

import com.sanad.app.domain.model.RecognizedField
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class RawRecordDataTest {
    @Test fun greedyTextWhitespaceAndArabicArePreservedBeforeCorrections() {
        val capture=RawRecordData("Pregnancy","2.1.0")
        capture.ocr("platelets","numeric","numeric-model"," 2Z0\n","2Z0",.8f,180,48)
        capture.ocr("name","arabic","arabic-model","  عائشة  ","عائشة",.7f,300,48)
        val data=JSONObject(capture.finish(listOf(RecognizedField("platelets","270",.9f,"2Z0"))))
        assertEquals(" 2Z0\n",data.getJSONArray("observations").getJSONObject(0).getString("raw_text"))
        assertEquals("  عائشة  ",data.getJSONArray("observations").getJSONObject(1).getString("raw_text"))
        assertEquals("2Z0",data.getJSONObject("fields").getJSONObject("platelets").getString("raw_value"))
        assertTrue(data.getJSONObject("fields").getJSONObject("platelets").getBoolean("observed"))
        assertEquals("before_field_processing",data.getString("stage"))
    }
    @Test fun checkboxProbabilityIsCapturedBeforeThresholdAndMissingFieldsAreNotInventedObservations() {
        val capture=RawRecordData("RecordDetails")
        capture.checkbox("high_risk_pregnancy",null,.42f,true)
        val data=JSONObject(capture.finish(listOf(RecognizedField("high_risk_pregnancy","false",.58f),RecognizedField("region","",0f))))
        assertEquals(.42,data.getJSONArray("observations").getJSONObject(0).getDouble("probability"),.0001)
        assertFalse(data.getJSONObject("fields").getJSONObject("region").getBoolean("observed"))
        assertEquals("false",data.getJSONObject("fields").getJSONObject("high_risk_pregnancy").getString("raw_value"))
    }
    @Test fun fallbackKeepsRawValuesAndWholePageText() {
        val raw="  2.6 kg\n٢٤/٠٥  "
        val data=JSONObject(RawRecordData.fromFields("NeonateEarlyPN",listOf(RecognizedField("weight_g","2600",1f," 2.6 kg ")),raw))
        assertEquals(raw,data.getString("raw_text"))
        assertEquals(" 2.6 kg ",data.getJSONObject("fields").getJSONObject("weight_g").getString("raw_value"))
    }
    @Test fun nonFiniteScoresDoNotBreakSnapshotOrScanning() {
        val capture=RawRecordData("RecordDetails")
        capture.ocr("region","latin","reader","raw","raw",Float.NaN,1,1)
        val data=JSONObject(capture.finish(listOf(RecognizedField("region","raw",Float.NaN))))
        assertTrue(data.getJSONArray("observations").getJSONObject(0).isNull("model_confidence"))
    }
}
