package com.sanad.app.infrastructure.ocr

/** Restore Arabic glyph order while preserving Latin runs and Unicode numbers. */
internal object ArabicCtcDecoding {
    private fun isArabicLetter(character: Char): Boolean = character.isLetter() &&
        (character.code in 0x0600..0x06ff || character.code in 0x0750..0x077f ||
            character.code in 0x08a0..0x08ff || character.code in 0xfb50..0xfdff || character.code in 0xfe70..0xfeff)

    fun containsArabicLetters(text: String): Boolean = text.any(::isArabicLetter)

    fun logicalOrder(text: String): String {
        val pieces = mutableListOf<String>()
        val run = StringBuilder()
        fun flush() {
            if (run.isNotEmpty()) { pieces.add(run.toString()); run.setLength(0) }
        }
        for (character in text) {
            if (!isArabicLetter(character)) {
                run.append(character)
            } else {
                flush()
                pieces.add(character.toString())
            }
        }
        flush()
        return pieces.asReversed().joinToString("")
    }
}
