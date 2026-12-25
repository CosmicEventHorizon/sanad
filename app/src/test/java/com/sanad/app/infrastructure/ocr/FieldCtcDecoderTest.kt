package com.sanad.app.infrastructure.ocr

import com.sanad.app.infrastructure.ocr.dayone.MobileGrammar
import org.junit.Assert.*
import org.junit.Test

class FieldCtcDecoderTest {
    private fun alternative(form:String,key:String,raw:String,alternatives:Map<Int,Map<String,Float>>):PpOcrResult? {
        val dictionary=listOf("")+(raw.map(Char::toString)+alternatives.values.flatMap { it.keys }).distinct()
        val values=FloatArray(raw.length*2*dictionary.size)
        for((i,char) in raw.withIndex()) {
            values[(i*2)*dictionary.size+dictionary.indexOf(char.toString())]=.99f
            alternatives[i].orEmpty().forEach { (token,prob)->values[(i*2)*dictionary.size+dictionary.indexOf(token)]=prob }
            values[(i*2+1)*dictionary.size]=1f
            values[(i*2)*dictionary.size]=.00001f
        }
        return FieldCtcDecoder.alternative(PpOcrResult(raw,.99f),values,raw.length*2,dictionary,
            CtcFieldGrammar(MobileGrammar(FieldRuleCatalog.configuration(form)),key))
    }

    @Test fun dateSeparatorsCanReplaceDigitsOrDiscardAnExtraGlyphUsingModelSupport() {
        assertEquals("24/05",alternative("MotherEarlyPP","consultation_date","24105",mapOf(2 to mapOf("/" to .01f)))!!.text)
        assertEquals("26/04",alternative("MotherEarlyPP","consultation_date","261/04",emptyMap())!!.text)
        assertNull(alternative("MotherEarlyPP","consultation_date","15/68/2025",emptyMap()))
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

    @Test fun syntaxSelectionNeverUsesRangesToChooseAMorePlausibleDigit() {
        val result=alternative("MotherEarlyPP","systolic_bp_mmhg","9Z9",mapOf(1 to mapOf("9" to .01f,"2" to .005f)))!!
        assertEquals("999",result.text)
        assertTrue(FormFieldValidation.check("MotherEarlyPP","systolic_bp_mmhg",result.text).issues.isNotEmpty())
        assertNull(alternative("MotherEarlyPP","systolic_bp_mmhg","999",emptyMap()))
    }

    @Test fun dateCharacterSelectionPrecedesCalendarAndMissingPartChecks() {
        val result=alternative("MotherEarlyPP","consultation_date","4Z/05",mapOf(1 to mapOf("7" to .01f,"2" to .005f)))!!
        assertEquals("47/05",result.text)
        val parts=PostReadParser.date(result.text)
        assertEquals(setOf(com.sanad.app.domain.model.DatePart.DAY,com.sanad.app.domain.model.DatePart.YEAR),parts.problems().keys)
    }

    @Test fun namesAndChoicesUseTheirOwnAlphabetWithoutWordGuessing() {
        assertEquals("MOHAMED",alternative("Delivery","patient_name","M0HAMED",mapOf(1 to mapOf("O" to .01f,"A" to .005f)))!!.text)
        assertEquals("OUI",alternative("Delivery","qualified_attendant_present","0UI",mapOf(0 to mapOf("O" to .01f)))!!.text)
        assertNull(alternative("Delivery","cesarean_indication","DYSTOCIE",emptyMap()))
        assertNull(alternative("Delivery","birth_weight_g","",emptyMap()))
    }
}
