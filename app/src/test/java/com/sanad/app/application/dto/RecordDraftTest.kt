package com.sanad.app.application.dto

import com.sanad.app.domain.model.ProcessedForm
import com.sanad.app.domain.model.RecognizedField
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class RecordDraftTest {
    @Test
    fun `consultation and delivery dates populate the common required visit date`() {
        for ((form,key) in listOf("early_postpartum_mother" to "consultation_date", "late_postnatal_newborn" to "consultation_date", "labor_and_delivery" to "delivery_date")) {
            val draft=RecordDraft.from(ProcessedForm(form,"file://scan.jpg",listOf(RecognizedField(key,"2026-01-30",.6f))))
            assertEquals("2026-01-30",draft.visitDate)
            assertEquals("2026-01-30",draft.formFields[key])
            assertTrue("visitDate" in draft.lowConfidenceKeys)
        }
    }

    @Test
    fun `forms without an explicit visit date keep an editable empty value and table cells`() {
        val draft=RecordDraft.from(ProcessedForm("identification_and_history","file://scan.jpg",listOf(RecognizedField("previous_deliveries[2].date","2021-05-17",.9f))))
        assertEquals("",draft.visitDate)
        assertEquals("2021-05-17",draft.formFields["previous_deliveries[2].date"])
    }

    @Test
    fun `pregnancy form preserves stable form fields and review flags`() {
        val draft = RecordDraft.from(
            ProcessedForm(
                formType = "pregnancy_monitoring",
                sourceImageUri = "file://scan.jpg",
                fields = listOf(
                    RecognizedField("form_number", "S1-42", 0.96f),
                    RecognizedField("patient_full_name", "Amina Diallo", 0.61f),
                    RecognizedField("risk_factors", "anemia,hypertension", 0.9f),
                ),
            )
        )

        assertEquals("S1-42", draft.patientId)
        assertEquals("Amina Diallo", draft.patientName)
        assertEquals("anemia,hypertension", draft.formFields["risk_factors"])
        assertTrue("patient_full_name" in draft.lowConfidenceKeys)
    }
}
