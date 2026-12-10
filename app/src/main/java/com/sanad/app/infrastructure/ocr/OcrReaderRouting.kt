package com.sanad.app.infrastructure.ocr

internal object OcrReaderRouting {
    fun routes(fieldRoute: String, predictedScript: String, confidence: Float): List<String> = when {
        fieldRoute in setOf("date","numeric","latin","arabic") -> listOf(fieldRoute)
        confidence < .8f -> listOf("latin","arabic")
        else -> listOf(predictedScript)
    }
}
