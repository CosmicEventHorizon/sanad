package com.sanad.app.application.dto
import com.sanad.app.domain.model.*
import org.junit.Assert.*
import org.junit.Test
class RecordDraftTest {
    @Test fun formNumberIsNeverUsedAsPatientIdentity() {
        val draft=RecordDraft.from(ProcessedForm("RecordDetails","fixture://form",listOf(RecognizedField("form_number","12345",.9f),RecognizedField("parturient_name","Combined handwritten name",.2f))))
        assertEquals("",draft.cin);assertEquals("",draft.firstName);assertEquals("",draft.lastName)
        assertEquals("12345",draft.formFields["form_number"]);assertFalse("parturient_name" in draft.lowConfidenceKeys)
    }
    @Test fun onlyExplicitCinIsUsed() {
        val draft=RecordDraft.from(ProcessedForm("MotherHistory","fixture://form",listOf(RecognizedField("cin","AB123",.9f))))
        assertEquals("AB123",draft.cin)
    }
}
