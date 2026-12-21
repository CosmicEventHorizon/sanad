package com.sanad.app.infrastructure.persistence.repository
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.time.format.ResolverStyle
/** Invalid OCR/review input requires correction; unanswered fields remain null. */
class FieldValues(private val values: Map<String,String>) {
    fun text(key: String) = values[key]?.trim()?.takeIf(String::isNotEmpty)
    private fun digits(value: String) = value.map { c -> Character.digit(c,10).takeIf { it >= 0 }?.let { ('0'.code + it).toChar() } ?: c }.joinToString("")
    fun date(key: String): String? = text(key)?.let { value ->
        val raw = digits(value)
        listOf("uuuu-MM-dd","dd/MM/uuuu","dd-MM-uuuu","dd.MM.uuuu").firstNotNullOfOrNull { pattern ->
            runCatching { LocalDate.parse(raw,DateTimeFormatter.ofPattern(pattern).withResolverStyle(ResolverStyle.STRICT)).toString() }.getOrNull()
        } ?: error("Invalid date for $key: use YYYY-MM-DD")
    }
    fun decimal(key: String): Double? = text(key)?.let {
        val n=digits(it).replace(',','.').replace('٫','.').toDoubleOrNull()
        require(n != null && n.isFinite()) { "Invalid number for $key" }; n
    }
    fun integer(key: String): Long? = text(key)?.let {
        val raw=digits(it)
        raw.toLongOrNull() ?: raw.replace(',','.').replace('٫','.').toDoubleOrNull()?.takeIf { n -> n.isFinite() && n % 1.0 == 0.0 && n >= Long.MIN_VALUE.toDouble() && n < Long.MAX_VALUE.toDouble() }?.toLong() ?: error("Invalid whole number for $key")
    }
    fun boolean(key: String): Boolean? = text(key)?.let {
        when(digits(it).lowercase()) {
            "true","1","yes","oui","checked","نعم" -> true
            "false","0","no","non","unchecked","لا" -> false
            else -> throw IllegalArgumentException("Invalid Boolean for $key")
        }
    }
}
