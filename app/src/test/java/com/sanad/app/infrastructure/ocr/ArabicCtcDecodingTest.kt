package com.sanad.app.infrastructure.ocr

import org.junit.Assert.assertEquals
import org.junit.Test

class ArabicCtcDecodingTest {
    @Test fun arabicGlyphsAreReversed() {
        assertEquals("قابلة", ArabicCtcDecoding.logicalOrder("ةلباق"))
    }
    @Test fun unicodeNumbersKeepTheirInternalOrder() {
        for (number in listOf("٤٩٥٢", "٣٧٫٣", "١٦/٠٤/٢٠٢٤", "4952", "37.3", "16/04/2024")) {
            assertEquals(number, ArabicCtcDecoding.logicalOrder(number))
        }
    }
    @Test fun latinRunsStayReadableInMixedText() {
        assertEquals("قابلة 12", ArabicCtcDecoding.logicalOrder(" 12ةلباق"))
    }
    @Test fun frenchAccentsAreNotArabicGlyphs() {
        assertEquals("Rabat-Salé-Kénitra", ArabicCtcDecoding.logicalOrder("Rabat-Salé-Kénitra"))
        org.junit.Assert.assertFalse(ArabicCtcDecoding.containsArabicLetters("Rabat-Salé-Kénitra"))
        org.junit.Assert.assertTrue(ArabicCtcDecoding.containsArabicLetters("قابلة"))
    }
}
