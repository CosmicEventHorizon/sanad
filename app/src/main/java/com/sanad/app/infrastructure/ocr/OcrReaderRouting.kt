package com.sanad.app.infrastructure.ocr

internal object OcrReaderRouting {
    // A high-probability space token must not beat a readable alternate script.
    fun confidenceForText(text: String, confidence: Float): Float = if (text.isBlank()) 0f else confidence
    fun routes(fieldRoute: String, predictedScript: String, confidence: Float): List<String> = when {
        fieldRoute in setOf("date","numeric","latin","arabic") -> listOf(fieldRoute)
        // Script classifiers trained on clean crops can be confidently wrong on camera ink.
        // Check the actual readings; a page majority must never suppress the other script.
        else -> listOf("latin","arabic")
    }

    fun score(text: String, confidence: Float, route: String): Float {
        val letters = text.filter(Char::isLetter)
        if (text.isBlank()) return 0f
        if (route !in setOf("latin", "arabic") || letters.isEmpty()) return confidence
        fun arabic(c: Char) = c.code in 0x0600..0x06ff || c.code in 0x0750..0x077f ||
            c.code in 0x08a0..0x08ff || c.code in 0xfb50..0xfdff || c.code in 0xfe70..0xfeff
        val matching = letters.count { if (route == "arabic") arabic(it)
            else Character.UnicodeScript.of(it.code) == Character.UnicodeScript.LATIN }
        val purity = matching.toFloat() / letters.length
        // Mixed-script hallucinations must not beat a coherent alternate reading.
        return confidence * purity * purity
    }
}
