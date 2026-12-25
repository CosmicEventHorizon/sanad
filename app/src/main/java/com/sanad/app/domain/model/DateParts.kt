package com.sanad.app.domain.model

import java.time.LocalDate
import java.time.YearMonth

enum class DatePart { DAY, MONTH, YEAR }
enum class DatePartProblem { MISSING, INVALID }

/** A partial date is explicit data, never a reason to invent its missing year. */
data class DateParts(val day: String = "",val month: String = "",val year: String = "") {
    val isBlank get() = listOf(day,month,year).all(String::isBlank)
    fun problems(): Map<DatePart,DatePartProblem> {
        if(isBlank)return emptyMap()
        val result=linkedMapOf<DatePart,DatePartProblem>()
        fun component(part:DatePart,value:String,range:IntRange,length:IntRange):Int? {
            if(value.isBlank()) { result[part]=DatePartProblem.MISSING;return null }
            val n=value.toIntOrNull()
            if(value.length !in length || !value.all { it in '0'..'9' } || n==null || n !in range) {
                result[part]=DatePartProblem.INVALID;return null
            }
            return n
        }
        val d=component(DatePart.DAY,day,1..31,1..2)
        val m=component(DatePart.MONTH,month,1..12,1..2)
        val y=component(DatePart.YEAR,year,1900..2100,4..4)
        // Without a year, February 29 remains possible; only the year is missing.
        if(d!=null && m!=null && d>YearMonth.of(y ?: 2000,m).lengthOfMonth())result[DatePart.DAY]=DatePartProblem.INVALID
        return result
    }
    fun value():String {
        if(isBlank)return ""
        if(problems().isEmpty())return LocalDate.of(year.toInt(),month.toInt(),day.toInt()).toString()
        return listOf(day,month,year).joinToString("/").trimEnd('/')
    }
    fun with(part:DatePart,text:String)=when(part) {
        DatePart.DAY->copy(day=text);DatePart.MONTH->copy(month=text);DatePart.YEAR->copy(year=text)
    }
}
