package com.sanad.app.infrastructure.ocr

import com.sanad.app.infrastructure.ocr.dayone.MobileGrammar
import org.junit.Assert.*
import org.junit.Test

class FieldCtcDecoderTest {
    private fun alternative(form:String,key:String,raw:String,alternatives:Map<Int,Map<String,Float>>,
                            frameAlternatives:Map<Int,Map<String,Float>> = emptyMap(),glyphBlank:Float=.00001f):PpOcrResult? {
        val dictionary=listOf("")+(raw.map(Char::toString)+alternatives.values.flatMap { it.keys }+frameAlternatives.values.flatMap { it.keys }).distinct()
        val values=FloatArray(raw.length*2*dictionary.size)
        for((i,char) in raw.withIndex()) {
            values[(i*2)*dictionary.size+dictionary.indexOf(char.toString())]=.99f
            alternatives[i].orEmpty().forEach { (token,prob)->values[(i*2)*dictionary.size+dictionary.indexOf(token)]=prob }
            values[(i*2+1)*dictionary.size]=1f
            values[(i*2)*dictionary.size]=glyphBlank
        }
        frameAlternatives.forEach { (frame,tokens)->tokens.forEach { (token,p)->values[frame*dictionary.size+dictionary.indexOf(token)]=p } }
        for(t in 0 until raw.length*2) {
            val sum=dictionary.indices.sumOf { values[t*dictionary.size+it].toDouble() }.toFloat()
            dictionary.indices.forEach { values[t*dictionary.size+it]/=sum }
        }
        return FieldCtcDecoder.alternative(PpOcrResult(raw,.99f),values,raw.length*2,dictionary,
            CtcFieldGrammar(MobileGrammar(FieldRuleCatalog.configuration(form)),key))
    }

    @Test fun dateSeparatorsCanReplaceDigitsOrDiscardAnExtraGlyphUsingModelSupport() {
        assertEquals("24/05",alternative("MotherEarlyPP","consultation_date","24105",mapOf(2 to mapOf("/" to .01f)))!!.text)
        assertEquals("26/04",alternative("MotherEarlyPP","consultation_date","261/04",emptyMap())!!.text)
        assertNull(alternative("MotherEarlyPP","consultation_date","15/68/2025",emptyMap(),glyphBlank=0f))
    }

    @Test fun calendarAlternativesUseActualSupportEvenWhenTheWrongDigitIsConfident() {
        val result=alternative("MotherHistory","MotherHistoryDelivery[0].date","15/68/2025",mapOf(3 to mapOf("0" to .01f)))!!
        assertEquals("2025-08-15",PostReadParser.date(result.text).value())
        assertEquals("15/68/2025",result.unconstrainedText)
    }

    @Test fun fullSequenceEvidencePreservesRepeatedMonthDigitsAndSeparatorAlternatives() {
        val result=alternative("MotherHistory","MotherHistoryPregnancyAnomaly[0].date","121112025",
            mapOf(2 to mapOf("/" to .01f)),mapOf(9 to mapOf("/" to .01f)))!!
        assertEquals("2025-11-12",PostReadParser.date(result.text).value())
        assertNull(alternative("MotherHistory","MotherHistoryPregnancyAnomaly[0].date","12112025",emptyMap()))
        assertNull(alternative("MotherHistory","MotherHistoryPregnancyAnomaly[0].date","12/11/2025",emptyMap()))
    }

    @Test fun unsupportedDateChangesKeepTheOriginalAndKnownPartsCannotDisappear() {
        assertNull(alternative("MotherHistory","MotherHistoryDelivery[0].date","35/16/2025",emptyMap(),glyphBlank=0f))
        val grammar=CtcFieldGrammar(MobileGrammar(FieldRuleCatalog.configuration("MotherEarlyPP")),"consultation_date")
        assertFalse(grammar.preservesDateParts("15/68/2025","2025"))
        assertFalse(grammar.preservesDateParts("121112025","12/11"))
        assertTrue(grammar.preservesDateParts("24/05","24/05"))
        assertFalse(grammar.preservesDateParts("24/05","24/05/2026"))
        assertFalse(grammar.preservesDateParts("24105","24/05/2026"))
        assertTrue(grammar.preservesDateParts("8/1112026","8/11/2026"))
        assertTrue(grammar.preservesDateParts("15106/2023","15/06/2023"))
        assertTrue(grammar.preservesDateParts("11/0112023","11/01/2023"))
        assertFalse(grammar.preservesDateParts("/05/2026","24/05/2026"))
        assertFalse(grammar.preservesDateParts("05/2026","24/05/2026"))
    }

    @Test fun changingDateStrokeCountKeepsTheBoundedIndependentConfirmation() {
        assertTrue(FormOcrConfig.needsDateConfirmation(PpOcrResult("12/1/2025",.6f,"121112025")))
        assertTrue(FormOcrConfig.needsDateConfirmation(PpOcrResult("26/04",.6f,"261/04")))
        assertFalse(FormOcrConfig.needsDateConfirmation(PpOcrResult("15/08/2025",.1f,"15/68/2025")))
        assertFalse(FormOcrConfig.needsDateConfirmation(PpOcrResult("24/05",.1f)))
    }

    @Test fun highestDigitWinsEvenAtOnePercentAndOriginalReadingIsRetained() {
        val result=alternative("MotherEarlyPP","systolic_bp_mmhg","1Z0",mapOf(1 to mapOf("7" to .01f,"2" to .005f)))!!
        assertEquals("170",result.text);assertEquals("1Z0",result.unconstrainedText)
        assertFalse(FieldReviewPolicy.flaggedKeys("MotherEarlyPP",listOf(
            com.sanad.app.domain.model.RecognizedField("systolic_bp_mmhg",result.text,result.confidence))).contains("systolic_bp_mmhg"))
    }

    @Test fun adjacentReplacementDigitsAreNotCollapsedOrDeleted() {
        assertEquals("220",alternative("MotherEarlyPP","systolic_bp_mmhg","2Z0",mapOf(1 to mapOf("2" to .01f,"7" to .005f)))!!.text)
    }

    @Test fun unsupportedNumericOutliersAreRetainedForFinalValidation() {
        val result=alternative("MotherEarlyPP","systolic_bp_mmhg","9Z9",mapOf(1 to mapOf("9" to .01f,"2" to .005f)))!!
        assertEquals("999",result.text)
        assertTrue(FormFieldValidation.check("MotherEarlyPP","systolic_bp_mmhg",result.text).issues.isNotEmpty())
        assertNull(alternative("MotherEarlyPP","systolic_bp_mmhg","999",emptyMap()))
    }

    @Test fun modelSupportedAlternativesCanImproveANumericRangeAfterUnitParsing() {
        val result=alternative("MotherEarlyPP","temperature_c","86",mapOf(0 to mapOf("3" to .01f)))!!
        assertEquals("36",result.text)
        assertNull(alternative("MotherEarlyPP","temperature_c","86",emptyMap()))
        assertNull(alternative("MotherEarlyPP","temperature_c","36",emptyMap()))
        assertNull(alternative("Pregnancy","PregnancyVisit[0].hemoglobin_g_dl","20.6",mapOf(0 to mapOf("1" to .01f))))
    }

    @Test fun dateCharacterSelectionPrecedesCalendarAndMissingPartChecks() {
        val result=alternative("MotherEarlyPP","consultation_date","2Z/05",mapOf(1 to mapOf("7" to .01f,"2" to .005f)))!!
        assertEquals("27/05",result.text)
        val parts=PostReadParser.date(result.text)
        assertEquals(setOf(com.sanad.app.domain.model.DatePart.YEAR),parts.problems().keys)
    }

    @Test fun namesAndChoicesUseTheirOwnAlphabetWithoutWordGuessing() {
        assertEquals("MOHAMED",alternative("Delivery","patient_name","M0HAMED",mapOf(1 to mapOf("O" to .01f,"A" to .005f)))!!.text)
        assertEquals("OUI",alternative("Delivery","qualified_attendant_present","0UI",mapOf(0 to mapOf("O" to .01f)))!!.text)
        assertNull(alternative("Delivery","cesarean_indication","DYSTOCIE",emptyMap()))
        assertNull(alternative("Delivery","birth_weight_g","",emptyMap()))
    }
}
