package com.sanad.app.infrastructure.ocr

import com.sanad.app.application.dto.RecordDraft
import com.sanad.app.domain.model.ProcessedForm
import com.sanad.app.domain.model.RecognizedField
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeNotNull
import org.junit.Test
import java.io.File

/** Optional evaluation of externally supplied frozen readings; never a training input. */
class FieldReviewReplayTest {
    @Test fun evaluateTheProductionPolicyOnSuppliedReadings() {
        val input=System.getenv("SANAD_REVIEW_REPLAY_INPUT")
        assumeNotNull(input)
        val source=JSONObject(File(input!!).readText())
        val pages=source.getJSONArray("pages")
        val counters=linkedMapOf<String,Int>()
        val details=JSONArray()
        fun add(key:String,condition:Boolean=true) { if(condition)counters[key]=(counters[key] ?: 0)+1 }
        for(i in 0 until pages.length()) {
            val page=pages.getJSONObject(i);val form=page.getString("form")
            val data=page.getJSONArray("fields")
            val fields=(0 until data.length()).map { j->data.getJSONObject(j).let {
                RecognizedField(it.getString("key"),it.getString("value"),it.getDouble("confidence").toFloat())
            } }
            val issues=FormFieldValidation.issues(form,fields.associate { it.key to it.value })
            val before=fields.filter { it.confidence<.8f }.map { it.key }.toSet()+issues.keys
            val draft=RecordDraft.from(ProcessedForm(form,"evaluation://frozen-readings",fields,
                page.optBoolean("form_type_needs_review"),page.optBoolean("page_alignment_needs_review")))
            val after=draft.lowConfidenceKeys
            for(j in fields.indices) {
                val f=fields[j];val truth=data.getJSONObject(j)
                val old=f.key in before;val new=f.key in after
                add("all_fields");add("old_flags",old);add("new_flags",new)
                if(f.value.isBlank()) {
                    add("empty_fields");add("old_empty_flags",old);add("new_empty_flags",new)
                    assertFalse("$form.${f.key}: blanks are neutral",new)
                } else {
                    add("nonempty_fields");add("old_nonempty_flags",old);add("new_nonempty_flags",new)
                }
                if(f.key in issues) { add("validation_flags");assertTrue("$form.${f.key}: preserve validation warning",new) }
                if(truth.optString("kind")=="nonblank_text") {
                    val correct=truth.getBoolean("correct")
                    add("written_fields");add("written_correct",correct)
                    add("correct_written_old_flags",correct && old);add("correct_written_new_flags",correct && new)
                    add("incorrect_written_old_flags",!correct && old);add("incorrect_written_new_flags",!correct && new)
                    add("incorrect_written_missing",!correct && f.value.isBlank())
                    add("incorrect_nonempty_written",!correct && f.value.isNotBlank())
                    add("incorrect_nonempty_written_new_flags",!correct && f.value.isNotBlank() && new)
                    add("correct_valid_written",correct && f.key !in issues)
                    add("correct_valid_written_new_flags",correct && f.key !in issues && new)
                }
                details.put(JSONObject().put("form",form).put("field",f.key).put("value",f.value)
                    .put("confidence",f.confidence).put("flagged_before",old).put("flagged_after",new)
                    .put("issues",JSONArray(issues[f.key].orEmpty())))
            }
        }
        assertTrue("Warnings must decrease",counters.getValue("new_flags")<counters.getValue("old_flags"))
        val report=JSONObject().put("scope",source.getString("scope"))
            .put("thresholds_fitted_to_this_cohort",false).put("counts",JSONObject(counters)).put("fields",details)
        val output=checkNotNull(System.getenv("SANAD_REVIEW_REPLAY_OUTPUT"))
        File(output).writeText(report.toString(2))
        println("REVIEW_REPLAY="+JSONObject(counters))
    }
}
