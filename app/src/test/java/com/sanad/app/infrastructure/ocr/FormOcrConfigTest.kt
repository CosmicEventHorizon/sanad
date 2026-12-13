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
        for (form in listOf("identification_and_history", "current_pregnancy", "early_postnatal_newborn", "late_postnatal_newborn")) {
            for (route in listOf("latin", "numeric", "date")) {
                assertEquals(FormOcrConfig.Reader(FormOcrConfig.Engine.PP_OCR, FormOcrConfig.FAST_LATIN_DIRECTORY),
                    FormOcrConfig.reader(form, route, "models/dayone/$route"))
            }
        }
    }
    @Test fun fasterFormsKeepTheirSpecialists() {
        for (form in listOf("pregnancy_monitoring", "labor_and_delivery", "early_postpartum_mother", "late_postpartum_mother")) {
            for (route in listOf("latin", "numeric", "date")) {
                assertEquals(FormOcrConfig.Reader(FormOcrConfig.Engine.DAYONE, "models/dayone/$route"),
                    FormOcrConfig.reader(form, route, "models/dayone/$route"))
            }
        }
    }
    @Test fun arabicUsesItsOwnDictionaryIncludingArabicNumericForms() {
        assertEquals(FormOcrConfig.HANDWRITING_ARABIC_DIRECTORY, FormOcrConfig.reader("pregnancy_monitoring", "arabic", "models/dayone/arabic").directory)
        assertEquals(FormOcrConfig.FAST_ARABIC_DIRECTORY, FormOcrConfig.reader("early_postnatal_newborn", "arabic", "models/dayone/arabic").directory)
        assertEquals(FormOcrConfig.NUMERIC_ARABIC_DIRECTORY, FormOcrConfig.reader("current_pregnancy", "arabic", "models/dayone/arabic").directory)
        for (route in listOf("numeric", "date")) {
            assertEquals(FormOcrConfig.NUMERIC_ARABIC_DIRECTORY,
                FormOcrConfig.reader("current_pregnancy", route, "models/dayone/$route", "arabic").directory)
            assertEquals(FormOcrConfig.NUMERIC_ARABIC_DIRECTORY,
                FormOcrConfig.reader("labor_and_delivery", route, "models/dayone/$route", "arabic").directory)
            assertEquals("models/dayone/$route",
                FormOcrConfig.reader("pregnancy_monitoring", route, "models/dayone/$route", "arabic").directory)
        }
    }
}
