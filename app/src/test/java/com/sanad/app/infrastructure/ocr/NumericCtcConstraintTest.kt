package com.sanad.app.infrastructure.ocr

import org.junit.Assert.*
import org.junit.Test

class NumericCtcConstraintTest {
    private val dictionary=listOf("","2","7","0","Z")
    private val values=floatArrayOf(.01f,.95f,.01f,.01f,.02f, .01f,.01f,.35f,.01f,.62f, .01f,.01f,.01f,.95f,.02f)
    @Test fun alternativeUsesActualDigitProbabilitiesAndKeepsOriginalRead() {
        val result=NumericCtcConstraint.alternative(PpOcrResult("2Z0",.9f),values,3,dictionary,"0123456789") { it.all(Char::isDigit) }
        assertEquals("270",result!!.text);assertEquals("2Z0",result.unconstrainedText)
        assertTrue(result.confidence<=.65f)
    }
    @Test fun unusualValidNumbersAreNeverChangedToFitARange() {
        assertNull(NumericCtcConstraint.alternative(PpOcrResult("2700",.9f),values,3,dictionary,"0123456789") { it.all(Char::isDigit) })
    }
    @Test fun textWithoutDigitsDoesNotBecomeANumber() {
        assertNull(NumericCtcConstraint.alternative(PpOcrResult("N",.9f),values,3,dictionary,"0123456789") { it.all(Char::isDigit) })
    }
}
