package com.sanad.app.infrastructure.ocr

import com.sanad.app.domain.model.RecognizedField
import com.sanad.app.infrastructure.ocr.dayone.MobileGrammar
import org.json.JSONObject

/** Shared by OCR, manual review and saved views. Outliers are preserved, never clamped. */
object FormFieldValidation {
    data class Result(val value: String, val issues: List<String>, val confidence: Float) {
        val malformed get() = issues.any { it !in setOf("OUTSIDE_OCR_SANITY_RANGE", "OUTSIDE_TRANSCRIPTION_REVIEW_RANGE", "INFERRED_UNIT_REQUIRES_REVIEW", "INCOMPLETE_DATE_REQUIRES_REVIEW", "AMBIGUOUS_CENTURY_REQUIRES_REVIEW", "SYSTOLIC_NOT_GREATER_THAN_DIASTOLIC", "PARITY_EXCEEDS_GRAVIDITY") }
    }
    private val grammars by lazy { com.sanad.app.domain.schema.SchemaFields.types.keys.associateWith {
        MobileGrammar(FieldRuleCatalog.configuration(it))
    } }
    fun check(form: String, key: String, raw: String, confidence: Float = 1f): Result {
        if(raw.isBlank()) return Result(raw, emptyList(), confidence)
        val parsed=grammars.getValue(form).parse(key,raw,confidence.toDouble())
        val issues=parsed.getJSONArray("issues").let { a -> List(a.length()) { a.getString(it) } }
        val candidate=parsed.opt("value")
        val explicitMissing=parsed.optString("status") in setOf("UNKNOWN","NOT_APPLICABLE","NOT_PROVIDED")
        val value=when { explicitMissing -> "";candidate==null || candidate==JSONObject.NULL -> raw;candidate is Number -> java.math.BigDecimal(candidate.toString()).stripTrailingZeros().toPlainString();else -> candidate.toString() }
        return Result(value,issues,parsed.getDouble("confidence").toFloat())
    }
    fun issues(form: String, values: Map<String,String>): Map<String,List<String>> {
        val result=values.filterKeys { it in com.sanad.app.domain.schema.SchemaFields.types[form].orEmpty() }
            .mapValues { (key,value) -> check(form,key,value).issues }.filterValues { it.isNotEmpty() }.toMutableMap()
        fun flag(key: String, issue: String) { result[key]=result[key].orEmpty()+issue }
        fun number(key: String)=values[key]?.let { check(form,key,it).value }?.let(MobileGrammar::normalize)
            ?.replace(',','.')?.toDoubleOrNull()?.takeIf { it.isFinite() }
        for(key in values.keys.filter { it.endsWith("systolic_bp_mmhg") }) {
            val other=key.removeSuffix("systolic_bp_mmhg")+"diastolic_bp_mmhg"
            val systolic=number(key);val diastolic=number(other)
            if(systolic!=null && diastolic!=null && systolic<=diastolic) {
                flag(key,"SYSTOLIC_NOT_GREATER_THAN_DIASTOLIC");flag(other,"SYSTOLIC_NOT_GREATER_THAN_DIASTOLIC")
            }
        }
        val parity=number("parity");val gravidity=number("gravidity")
        if(parity!=null && gravidity!=null && parity>gravidity) {
            flag("parity","PARITY_EXCEEDS_GRAVIDITY");flag("gravidity","PARITY_EXCEEDS_GRAVIDITY")
        }
        return result
    }
    fun adjust(form: String, fields: List<RecognizedField>): List<RecognizedField> {
        val flagged=issues(form,fields.associate { it.key to it.value }).keys
        return fields.map { if(it.key in flagged) it.copy(confidence=minOf(.3f,it.confidence)) else it }
    }
}
