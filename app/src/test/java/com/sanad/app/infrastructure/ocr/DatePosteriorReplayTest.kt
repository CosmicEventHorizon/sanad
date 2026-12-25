package com.sanad.app.infrastructure.ocr

import com.sanad.app.infrastructure.ocr.dayone.MobileGrammar
import java.io.DataInputStream
import java.io.File
import java.util.zip.GZIPInputStream
import org.json.JSONObject
import org.junit.Assume.assumeNotNull
import org.junit.Assert.*
import org.junit.Test

/** Optional replay of exported inference evidence; never a training input. */
class DatePosteriorReplayTest {
    @Test fun replayExportedDateEvidence() {
        val path=System.getenv("SANAD_DATE_POSTERIOR")
        assumeNotNull(path)
        val file=File(path!!);val metadata=JSONObject(File(file.path+".json").readText())
        val dictionary=metadata.getJSONArray("dictionary").let { a->List(a.length()) { a.getString(it) } }
        val steps=metadata.getInt("time_steps");val values=FloatArray(steps*dictionary.size)
        DataInputStream(GZIPInputStream(file.inputStream())).use { input->values.indices.forEach { values[it]=input.readFloat() } }
        val raw=PpOcrResult(metadata.getString("raw"),metadata.getDouble("confidence").toFloat())
        val grammar=CtcFieldGrammar(MobileGrammar(FieldRuleCatalog.configuration(metadata.getString("form"))),metadata.getString("field"))
        val open=LatinCtcDecoder(null).decode(values,steps,dictionary,raw,weight=0.0,preserveNumbers=false)
        val guarded=NumericCtcConstraint.alternative(raw,values,steps,dictionary,dictionary.filter(grammar::allows).joinToString(""),valid=grammar::plausible)
        val recovered=FieldCtcDecoder.alternative(raw,values,steps,dictionary,grammar) ?: raw
        val report=JSONObject().put("raw",raw.text).put("open",open.text).put("guarded",guarded?.text)
            .put("recovered",recovered.text).put("normalized",PostReadParser.date(recovered.text).value())
        System.getenv("SANAD_DATE_POSTERIOR_REPORT")?.let { File(it).writeText(report.toString(2)) }
        System.getenv("SANAD_DATE_POSTERIOR_EXPECTED")?.let { assertEquals(it,PostReadParser.date(recovered.text).value()) }
        println("DATE_POSTERIOR_REPLAY=$report")
    }
}
