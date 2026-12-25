package com.sanad.app.infrastructure.ocr

import org.junit.Assert.*
import org.junit.Test

class LatinHandwritingPolicyTest {
    @Test fun preservesArabicAndStrongOriginalReadings() {
        assertFalse(FormOcrConfig.attemptLatinHandwriting(PpOcrResult("متابعة",.4f)))
        assertFalse(FormOcrConfig.attemptLatinHandwriting(PpOcrResult("Ahmed أحمد",.4f)))
        assertFalse(FormOcrConfig.attemptLatinHandwriting(PpOcrResult("word",.9f)))
    }
    @Test fun uncertainWordNeedsStrongComparableSecondReading() {
        val original=PpOcrResult("writing",.7f)
        assertTrue(FormOcrConfig.useLatinHandwriting(original,PpOcrResult("writings",.99f)))
        assertFalse(FormOcrConfig.useLatinHandwriting(original,PpOcrResult("writing",.99f)))
        assertFalse(FormOcrConfig.useLatinHandwriting(original,PpOcrResult("C",.99f)))
        assertFalse(FormOcrConfig.useLatinHandwriting(original,PpOcrResult("writer",.9f)))
    }
    @Test fun neverChangesDigitRunsIncludingIdentifiersAndDoses() {
        for(pair in listOf("B6" to "Be","AB123" to "AB128","drug 10mg" to "drug 20mg","word ١٢" to "word ١٣"))
            assertFalse(FormOcrConfig.useLatinHandwriting(PpOcrResult(pair.first,.6f),PpOcrResult(pair.second,.99f)))
        assertTrue(FormOcrConfig.useLatinHandwriting(PpOcrResult("writing 12",.6f),PpOcrResult("writings 12",.99f)))
    }
}
