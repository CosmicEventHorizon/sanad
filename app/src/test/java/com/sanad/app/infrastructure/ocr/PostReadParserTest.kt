package com.sanad.app.infrastructure.ocr

import com.sanad.app.application.dto.RecordDraft
import com.sanad.app.domain.model.*
import com.sanad.app.domain.schema.SchemaFields
import org.junit.Assert.*
import org.junit.Test

class PostReadParserTest {
    @Test fun partialDatesKeepTheirKnownPartsAndOnlyFlagTheMissingYear() {
        for(raw in listOf("24/05","24 / 05","٢٤/٠٥","24 mai","24mai")) {
            val date=PostReadParser.date(raw)
            assertEquals(raw,"24",date.day);assertEquals(raw,"05",date.month);assertEquals(raw,"",date.year)
            assertEquals(raw,mapOf(DatePart.YEAR to DatePartProblem.MISSING),date.problems())
            assertEquals("24/05",date.value())
        }
    }

    @Test fun completeDatesAreIsoAndTwoDigitYearsAreNeverGuessed() {
        for(raw in listOf("24/05/2026","2026-05-24","24 mai 2026","24052026","20260524","٢٤-٠٥-٢٠٢٦"))
            assertEquals(raw,"2026-05-24",PostReadParser.date(raw).value())
        val short=PostReadParser.date("24/05/26")
        assertEquals("26",short.year);assertEquals(mapOf(DatePart.YEAR to DatePartProblem.INVALID),short.problems())
    }

    @Test fun emptyAndMonthYearDatesHaveExplicitMissingComponents() {
        assertTrue(PostReadParser.date("  ").problems().isEmpty())
        for(raw in listOf("05/2026","2026-05"))assertEquals(DateParts(month="05",year="2026"),PostReadParser.date(raw))
        assertEquals(mapOf(DatePart.DAY to DatePartProblem.MISSING),PostReadParser.date("05/2026").problems())
        assertEquals(DateParts(year="2026"),PostReadParser.date("2026"))
    }

    @Test fun calendarErrorsOnlyFlagTheInvalidComponent() {
        assertEquals(mapOf(DatePart.DAY to DatePartProblem.INVALID),DateParts("31","02","2026").problems())
        assertEquals(mapOf(DatePart.YEAR to DatePartProblem.MISSING),DateParts("29","02","").problems())
        assertTrue(DateParts("29","02","2024").problems().isEmpty())
        assertEquals(mapOf(DatePart.MONTH to DatePartProblem.INVALID),DateParts("24","13","2026").problems())
    }

    @Test fun numericValuesLoseRecognizedUnitsAfterConversionToSchemaUnits() {
        fun parse(form:String,key:String,value:String)=PostReadParser.normalize(form,key,value)
        assertEquals("2.6",parse("MotherEarlyPP","weight_kg","2.6 kg"))
        assertEquals("2600",parse("NeonateEarlyPN","weight_g","2,6 kg"))
        assertEquals("2600",parse("Delivery","birth_weight_g","٢٫٦ كغ"))
        assertEquals("160",parse("Pregnancy","height_cm","1,60 m"))
        assertEquals("36.5",parse("MotherEarlyPP","temperature_c","36,5 °C"))
        assertEquals("12.5",parse("Pregnancy","PregnancyVisit[0].hemoglobin_g_dl","١٢٫٥ g/dL"))
        assertEquals("270000",parse("Pregnancy","PregnancyVisit[0].platelets_per_ul","270 ×10^9/L"))
        assertEquals("110",parse("MotherEarlyPP","systolic_bp_mmhg","110 / 70 mmHg"))
        assertEquals("70",parse("MotherEarlyPP","diastolic_bp_mmhg","110 / 70 mmHg"))
    }

    @Test fun invalidNumbersAndUnknownUnitsRemainVisibleForCorrection() {
        assertEquals("2Z0",PostReadParser.normalize("Pregnancy","PregnancyVisit[0].platelets_per_ul","2Z0"))
        assertEquals("2.6 stones",PostReadParser.normalize("Delivery","birth_weight_g","2.6 stones"))
        assertEquals("2.6 k9",PostReadParser.normalize("Delivery","birth_weight_g","2.6 k9"))
        assertTrue(FormFieldValidation.check("Delivery","birth_weight_g","2.6 stones").malformed)
        assertEquals(setOf("systolic_bp_mmhg","diastolic_bp_mmhg"),FormFieldValidation.issues("MotherEarlyPP",
            mapOf("systolic_bp_mmhg" to "70 mmHg","diastolic_bp_mmhg" to "90 mmHg")).keys)
    }

    @Test fun namesIdentifiersSentencesAndMedicalAbbreviationsHaveDifferentCasing() {
        assertEquals("Pas de fièvre. Bon état !",PostReadParser.sentence("  PAS   DE FIÈVRE. BON  ÉTAT ! "))
        assertEquals("HTA connue. Pas d’allergie.",PostReadParser.sentence("HTA  CONNUE. PAS D’ALLERGIE."))
        assertEquals("RAS",PostReadParser.sentence("ras"))
        assertEquals("Amina el Kadi",PostReadParser.name("  AMINA  EL   KADI "))
        assertEquals("McDonald",PostReadParser.name("McDonald"))
        assertEquals("CHU Ibn Sina",PostReadParser.name("CHU IBN SINA"))
        assertEquals("AB00123",PostReadParser.normalize("MotherHistory","cin"," ab00123 "))
        assertEquals("00123",PostReadParser.normalize("RecordDetails","form_number","00123"))
        assertEquals("لا توجد حمى",PostReadParser.sentence("  لا  توجد   حمى "))
    }

    @Test fun originalReadingsAreRetainedAndPartialDateComponentsAreAvailableInTheDraft() {
        val draft=RecordDraft.from(ProcessedForm("NeonateEarlyPN","test://source",listOf(
            RecognizedField("weight_g","2.6 kg",.1f),RecognizedField("consultation_date","24/05",.1f))))
        assertEquals("2600",draft.formFields["weight_g"])
        assertEquals("2.6 kg",draft.originalReadings["weight_g"])
        assertEquals(DateParts("24","05",""),draft.date("consultation_date"))
        assertTrue("consultation_date" in draft.lowConfidenceKeys)
        assertFalse("weight_g" in draft.lowConfidenceKeys)
    }

    @Test fun normalizationIsIdempotentAndEveryBlankSchemaFieldStaysBlank() {
        for((form,types) in SchemaFields.types)for(key in types.keys)assertEquals("$form.$key","",PostReadParser.normalize(form,key," \t "))
        for((form,key,raw) in listOf(Triple("Delivery","patient_name","AMINA  EL KADI"),
            Triple("Delivery","cesarean_indication","DYSTOCIE. HTA CONNUE"),
            Triple("Delivery","birth_weight_g","2.6kg"),Triple("Delivery","delivery_date","24/05/2026"))) {
            val value=PostReadParser.normalize(form,key,raw)
            assertEquals(value,PostReadParser.normalize(form,key,value))
        }
    }
}
