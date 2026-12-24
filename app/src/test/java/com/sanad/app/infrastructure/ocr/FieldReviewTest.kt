package com.sanad.app.infrastructure.ocr

import com.sanad.app.application.dto.RecordDraft
import com.sanad.app.domain.model.ProcessedForm
import com.sanad.app.domain.model.RecognizedField
import com.sanad.app.domain.schema.SchemaFields
import com.sanad.app.presentation.components.FormFieldGroups
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.io.File

class FieldReviewTest {
    @Test fun missingDetectionsNeverHideEditableFieldsOnAnyForm() {
        for((form,types) in SchemaFields.types) {
            val draft=RecordDraft.from(ProcessedForm(form,"test://image",listOf(RecognizedField(types.keys.first(),"",0f))))
            assertEquals(form,types.keys,draft.formFields.keys)
            val visible=FormFieldGroups.build(form,draft.formFields.keys).flatMap { it.allKeys }
            assertEquals(form,types.keys.filter { it!="cin" && !FormFieldGroups.structural(it) }.toSet(),visible.toSet())
            assertEquals(visible.size,visible.toSet().size)
        }
    }
    @Test fun plateletLettersNeverBecomeAnAcceptedOrGuessedNumber() {
        val result=FormFieldValidation.check("Pregnancy","PregnancyVisit[0].platelets_per_ul","2Z0",.99f)
        assertEquals("2Z0",result.value)
        assertTrue(result.malformed)
        assertTrue(result.confidence<=.3f)
        assertTrue(FormOcrConfig.needsSpecialist(result.issues))
    }
    @Test fun plateletScaleRequiresAnExplicitUnitAndPreservesBareOutlier() {
        fun check(value: String)=FormFieldValidation.check("Pregnancy","PregnancyVisit[0].platelets_per_ul",value,.99f)
        assertEquals("270000",check("270 ×10^9/L").value)
        assertTrue(check("270 ×10^9/L").issues.isEmpty())
        assertEquals("270",check("270").value)
        assertTrue(check("270").issues.contains("OUTSIDE_TRANSCRIPTION_REVIEW_RANGE"))
        assertTrue(check("270").confidence<=.3f)
        assertFalse(FormOcrConfig.needsSpecialist(check("270").issues))
    }
    @Test fun outliersLoseConfidenceWithoutBeingChangedOrRejected() {
        for((form,types) in SchemaFields.types) {
            for((key,type) in types.filterValues { it in setOf("INTEGER","REAL") }) {
                if(FormFieldGroups.structural(key))continue
                val result=FormFieldValidation.check(form,key,"999999999",.99f)
                assertEquals("$form.$key", "999999999",result.value)
                assertTrue("$form.$key",result.issues.contains("OUTSIDE_TRANSCRIPTION_REVIEW_RANGE"))
                assertTrue("$form.$key",result.confidence<=.3f)
                assertFalse("$form.$key",result.malformed)
            }
        }
    }
    @Test fun unitsArabicDigitsAndDatesRemainStrict() {
        val hb=FormFieldValidation.check("Pregnancy","PregnancyVisit[8].hemoglobin_g_dl","١٢٫٥ g/dL")
        assertEquals("12.5",hb.value);assertTrue(hb.issues.isEmpty())
        assertTrue(FormFieldValidation.check("Pregnancy","PregnancyVisit[0].platelets_per_ul","270.5").malformed)
        assertTrue(FormFieldValidation.check("Pregnancy","expected_delivery_date","31/02/2026").malformed)
        assertEquals("2026-12-24",FormFieldValidation.check("Delivery","delivery_date","24/12/2026").value)
        assertEquals("42.5",FormFieldValidation.check("Delivery","cesarean_indication","42.5").value)
        assertEquals("A.0",FormFieldValidation.check("Delivery","patient_name","A.0").value)
    }
    @Test fun pressureAndObstetricContradictionsAreFlaggedTogether() {
        val values=mapOf("PregnancyVisit[8].systolic_bp_mmhg" to "70","PregnancyVisit[8].diastolic_bp_mmhg" to "90")
        assertEquals(values.keys,FormFieldValidation.issues("Pregnancy",values).keys)
        assertTrue(FormFieldValidation.issues("Pregnancy",values).values.all { "SYSTOLIC_NOT_GREATER_THAN_DIASTOLIC" in it })
        assertTrue(FormFieldValidation.issues("MotherHistory",mapOf("parity" to "5","gravidity" to "2")).values.all { "PARITY_EXCEEDS_GRAVIDITY" in it })
    }
    @Test fun labelsAndGeneratedRulesCoverEveryFieldAndMatchOtaAssets() {
        val root=File("src/main/assets/forms").takeIf { it.exists() } ?: File("app/src/main/assets/forms")
        for((form,types) in SchemaFields.types) {
            val template=JSONObject(File(root,"$form/template.json").readText());val fields=template.getJSONArray("sections").getJSONObject(0).getJSONArray("fields")
            for(i in 0 until fields.length()) {
                val field=fields.getJSONObject(i);val key=field.getString("id")
                assertNotEquals(key,field.getString("label"));assertFalse(field.getString("label").contains('_'))
                assertFalse(field.getString("label_en").contains('_'))
            }
            val shipped=JSONObject(File(root,"$form/grammar.json").readText()).getJSONObject("rules")
            val generated=FieldRuleCatalog.configuration(form).getJSONObject("rules")
            for(key in types.keys)assertTrue("$form.$key",shipped.getJSONObject(key).similar(generated.getJSONObject(key)))
        }
    }
}
