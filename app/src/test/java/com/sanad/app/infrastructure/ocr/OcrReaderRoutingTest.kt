package com.sanad.app.infrastructure.ocr

import org.junit.Assert.assertEquals
import org.junit.Test

class OcrReaderRoutingTest {
    @Test fun whitespaceCannotOutrankAReadableAlternateScript() {
        assertEquals(0f,OcrReaderRouting.confidenceForText("  ",.99f))
        assertEquals(.95f,OcrReaderRouting.confidenceForText("متابعة عادية",.95f))
    }
    @Test fun specialistsOverrideScriptPrediction() {
        for (prediction in listOf("latin","arabic")) {
            assertEquals(listOf("date"),OcrReaderRouting.routes("date",prediction,.9f))
            assertEquals(listOf("numeric"),OcrReaderRouting.routes("numeric",prediction,.9f))
        }
    }
    @Test fun confidentCropsUseTheirDetectedScript() {
        assertEquals(listOf("arabic"),OcrReaderRouting.routes("auto","arabic",.99f))
        assertEquals(listOf("latin"),OcrReaderRouting.routes("auto","latin",.99f))
    }
    @Test fun uncertainCropsTryBothReaders() {
        assertEquals(listOf("latin","arabic"),OcrReaderRouting.routes("auto","arabic",.4f))
        assertEquals(listOf("arabic"),OcrReaderRouting.routes("auto","arabic",.9f))
    }
}
