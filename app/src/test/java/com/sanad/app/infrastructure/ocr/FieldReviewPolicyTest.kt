package com.sanad.app.infrastructure.ocr

import com.sanad.app.application.dto.RecordDraft
import com.sanad.app.domain.model.ProcessedForm
import com.sanad.app.domain.model.RecognizedField
import com.sanad.app.domain.schema.SchemaFields
import org.junit.Assert.*
import org.junit.Test

class FieldReviewPolicyTest {
    @Test fun emptyAndMissingFieldsStayEditableWithoutWarningsOnEveryForm() {
        for((form,types) in SchemaFields.types) {
            val fields=types.keys.mapIndexed { i,key->RecognizedField(key,if(i%2==0)"" else "  ",0f) }
            val draft=RecordDraft.from(ProcessedForm(form,"test://empty",fields))
            assertEquals(form,emptySet<String>(),draft.lowConfidenceKeys)
            assertEquals(types.keys,draft.formFields.keys)
        }
    }

    @Test fun reliableCappedTextAndPlausibleNumbersDoNotNeedAutomaticReview() {
        val fields=listOf(RecognizedField("patient_name","Amina",.60f),
            RecognizedField("cesarean_indication","Dystocie",.48f),
            RecognizedField("birth_weight_g","3200",.42f),
            RecognizedField("delivery_date","2026-12-25",.60f))
        assertTrue(FieldReviewPolicy.flaggedKeys("Delivery",fields).isEmpty())
    }

    @Test fun plausibleValuesAreNotFlaggedAtAnyOcrConfidence() {
        for(confidence in listOf(0f,.1f,.5f,.99f,Float.NaN,Float.POSITIVE_INFINITY)) {
            assertTrue(FieldReviewPolicy.flaggedKeys("Delivery",listOf(
                RecognizedField("patient_name","Amina",confidence),
                RecognizedField("birth_weight_g","3200",confidence),
                RecognizedField("delivery_date","2026-12-25",confidence),
                RecognizedField("instruments_forceps","false",confidence),
                RecognizedField("delivery_setting","SUPERVISED",confidence))).isEmpty())
        }
    }

    @Test fun checkboxFalseAndNumericZeroAreNotTreatedAsEmpty() {
        assertEquals(setOf("birth_weight_g"),FieldReviewPolicy.flaggedKeys("Delivery",
            listOf(RecognizedField("instruments_forceps","false",.5f),RecognizedField("birth_weight_g","0",.99f))))
        assertTrue(FieldReviewPolicy.flaggedKeys("Delivery",listOf(RecognizedField("instruments_forceps","false",.9f))).isEmpty())
    }

    @Test fun grammarAndRangesTakePriorityOverHighModelConfidence() {
        val cases=listOf(Triple("Pregnancy","PregnancyVisit[0].platelets_per_ul","2Z0"),
            Triple("Pregnancy","PregnancyVisit[0].platelets_per_ul","270"),
            Triple("Delivery","delivery_date","31/02/2026"),
            Triple("Delivery","birth_weight_g","99999999"))
        for((form,key,value) in cases)assertEquals(setOf(key),FieldReviewPolicy.flaggedKeys(form,listOf(RecognizedField(key,value,.99f))))
        val pressure=listOf(RecognizedField("systolic_bp_mmhg","70",.99f),RecognizedField("diastolic_bp_mmhg","90",.99f))
        assertEquals(pressure.map { it.key }.toSet(),FieldReviewPolicy.flaggedKeys("MotherEarlyPP",pressure))
    }
}
