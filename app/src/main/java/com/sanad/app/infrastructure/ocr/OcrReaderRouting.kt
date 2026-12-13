package com.sanad.app.infrastructure.ocr

internal object OcrReaderRouting {
    // A high-probability space token must not beat a readable alternate script.
    fun confidenceForText(text: String, confidence: Float): Float = if (text.isBlank()) 0f else confidence
    fun routes(fieldRoute: String, predictedScript: String, confidence: Float): List<String> = when {
        fieldRoute in setOf("date","numeric","latin","arabic") -> listOf(fieldRoute)
        confidence < .8f -> listOf("latin","arabic")
        else -> listOf(predictedScript)
    }
}
