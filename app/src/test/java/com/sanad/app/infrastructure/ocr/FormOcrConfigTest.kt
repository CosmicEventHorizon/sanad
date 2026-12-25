package com.sanad.app.infrastructure.ocr

import org.junit.Assert.assertEquals
import org.junit.Test

class FormOcrConfigTest {
    @Test fun invalidNumericReadsFallBackWithoutRetryingUnitReviewAlone() {
        org.junit.Assert.assertFalse(FormOcrConfig.needsSpecialist(emptyList()))
        org.junit.Assert.assertFalse(FormOcrConfig.needsSpecialist(listOf("INFERRED_UNIT_REQUIRES_REVIEW")))
        org.junit.Assert.assertTrue(FormOcrConfig.needsSpecialist(listOf("UNKNOWN_OR_WRONG_UNIT")))
        org.junit.Assert.assertTrue(FormOcrConfig.needsSpecialist(listOf("INVALID_OR_AMBIGUOUS_DATE")))
    }
    @Test fun slowerFormsUseCtcForLatinNumbersAndDates() {
        for (form in listOf("MotherHistory", "Pregnancy", "NeonateEarlyPN", "NeonateLatePN")) {
            for (route in listOf("latin", "numeric", "date")) {
                assertEquals(FormOcrConfig.Reader(FormOcrConfig.Engine.PP_OCR, if(route=="latin")FormOcrConfig.FAST_LATIN_DIRECTORY else FormOcrConfig.FAST_NUMERIC_DIRECTORY),
                    FormOcrConfig.reader(form, route, "models/dayone/$route"))
            }
        }
    }
    @Test fun textHeavyFormsAlsoUseTheCompactReader() {
        for (form in listOf("RecordDetails", "Delivery", "MotherEarlyPP", "MotherLatePP")) {
            for (route in if(form=="RecordDetails") listOf("latin", "numeric", "date") else listOf("latin")) {
                assertEquals(FormOcrConfig.Reader(FormOcrConfig.Engine.PP_OCR, if(route=="latin")FormOcrConfig.FAST_LATIN_DIRECTORY else FormOcrConfig.FAST_NUMERIC_DIRECTORY),
                    FormOcrConfig.reader(form, route, "models/dayone/$route"))
            }
        }
    }
    @Test fun arabicUsesItsOwnDictionaryIncludingArabicNumericForms() {
        assertEquals(FormOcrConfig.HANDWRITING_ARABIC_DIRECTORY, FormOcrConfig.reader("RecordDetails", "arabic", "models/dayone/arabic").directory)
        assertEquals(FormOcrConfig.FAST_ARABIC_DIRECTORY, FormOcrConfig.reader("NeonateEarlyPN", "arabic", "models/dayone/arabic").directory)
        assertEquals(FormOcrConfig.NUMERIC_ARABIC_DIRECTORY, FormOcrConfig.reader("Pregnancy", "arabic", "models/dayone/arabic").directory)
        for (route in listOf("numeric", "date")) {
            assertEquals(FormOcrConfig.NUMERIC_ARABIC_DIRECTORY,
                FormOcrConfig.reader("Pregnancy", route, "models/dayone/$route", "arabic").directory)
            assertEquals(FormOcrConfig.NUMERIC_ARABIC_DIRECTORY,
                FormOcrConfig.reader("Delivery", route, "models/dayone/$route", "arabic").directory)
            assertEquals("models/dayone/$route",
                FormOcrConfig.reader("RecordDetails", route, "models/dayone/$route", "arabic").directory)
        }
    }
}
