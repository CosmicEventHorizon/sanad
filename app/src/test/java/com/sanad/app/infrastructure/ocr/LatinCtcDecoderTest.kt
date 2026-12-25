package com.sanad.app.infrastructure.ocr

import org.junit.Assert.*
import org.junit.Test

class LatinCtcDecoderTest {
    @Test fun numericPathsRetainRepeatedDigitsSeparatedByBlank() {
        val values=FloatArray(10) { if(it%2==0).4f else .6f }
        val result=LatinCtcDecoder(null).decode(values,5,listOf("","1"),PpOcrResult("1",.6f),weight=0.0,preserveNumbers=false)
        assertEquals("11",result.text)
    }
    @Test fun languagePathsPreserveStandaloneNumbersAndYears() {
        assertFalse(LatinCtcDecoder.preservesNumbers("12 Rue A","13 Rue A"))
        assertFalse(LatinCtcDecoder.preservesNumbers("Le 2/03/24","Le 2/03/2024"))
        assertTrue(LatinCtcDecoder.preservesNumbers("12 Rve A","12 Rue A"))
        assertTrue(LatinCtcDecoder.preservesNumbers("El1e","Elle"))
        assertFalse(LatinCtcDecoder.preservesNumbers("Aucune","Aucune 1"))
    }
}
