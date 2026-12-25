package com.sanad.app.infrastructure.ocr

import com.sanad.app.infrastructure.ocr.dayone.MobileGrammar
import java.util.Locale

/** Field syntax and candidate plausibility. UI warnings run only after final parsing. */
class CtcFieldGrammar(private val grammar:MobileGrammar,private val key:String) {
    private val rule=grammar.ruleFor(key)
    private val type=rule.getString("type")
    val date=type=="date"
    val numeric=type in setOf("integer","double","date")
    private val person=type=="string" && key.substringAfterLast('.') in setOf(
        "patient_name","parturient_name","spouse_name","first_name","last_name","patient_name_as_written","parturient_name_as_written")
    private val units=rule.optJSONObject("unit_aliases")?.keys()?.asSequence()?.map(MobileGrammar::unit)?.toSet().orEmpty()
    private val unitFixes=rule.optJSONObject("unit_policy")?.optJSONObject("ocr_substitutions")?.keys()?.asSequence()
        ?.map(MobileGrammar::unit)?.toSet().orEmpty()
    private val choices:Set<String> = when(type) {
        "boolean" -> setOf("true","false","yes","no","oui","non","1","0","checked","unchecked","x","نعم","لا")
        "enum","array" -> {
            val allowed=if(type=="array")rule.getJSONObject("items").getJSONArray("values") else rule.getJSONArray("values")
            val canonical=(0 until allowed.length()).map { allowed.getString(it) }.toSet()
            val aliases=grammar.aliases()
            canonical+aliases?.keys()?.asSequence()?.filter { aliases.getString(it) in canonical }?.toSet().orEmpty()
        }
        else -> emptySet()
    }.map(::foldChoice).toSet()
    private val monthLetters="januaryjanvierfebruaryfevrierfebvrmarchmarsaprilavrilmaymaijunejuinjulyjuilletaugustaoutseptemberseptembreoctoberoctobrenovembernovembredecemberdecembreينايرفبرايرمارسأبريلم ايويونيويوليوأغسطسسبتمبرأكتوبرنوفمبرديسمبر"
    private val alphabet=when {
        type=="date" -> (grammar.ocrAlphabet(key).orEmpty()+monthLetters+monthLetters.uppercase(Locale.ROOT)).toSet()
        numeric -> grammar.ocrAlphabet(key).orEmpty().toSet()
        choices.isNotEmpty() -> (choices.joinToString("")+choices.joinToString("").uppercase(Locale.ROOT)+"_ ").toSet()
        else -> null
    }
    private fun foldChoice(text:String)=MobileGrammar.fold(text.replace('_',' '))
    fun allows(token:String):Boolean = token.isNotEmpty() && token.all { char->
        when {
            char=='\uFFFD' || Character.isISOControl(char) -> false
            person -> char.isLetter() || Character.getType(char).toInt() in setOf(Character.NON_SPACING_MARK.toInt(),Character.COMBINING_SPACING_MARK.toInt()) || char in " -.'’"
            alphabet!=null -> char in alphabet
            else -> true
        }
    }
    fun prefix(raw:String):Boolean {
        val text=MobileGrammar.normalize(raw)
        if(text.isEmpty())return true
        if(choices.isNotEmpty()) {
            val folded=foldChoice(text)
            return choices.any { it.startsWith(folded) || (ArabicCtcDecoding.containsArabicLetters(folded) && it.endsWith(folded)) }
        }
        if(date)return datePrefix(text)
        if(numeric) {
            if(text in setOf("+","-",".",","))return true
            val first=Regex("^[+-]?(?:[0-9]+(?:[.,][0-9]*)?|[.,][0-9]*)").find(text)
            if(first==null)return ArabicCtcDecoding.containsArabicLetters(text) && units.any { it.startsWith(MobileGrammar.unit(text)) || it.endsWith(MobileGrammar.unit(text)) }
            var rest=text.substring(first.range.last+1).trim()
            if(key.endsWith("bp_mmhg") && rest.startsWith('/')) {
                rest=rest.drop(1).trim()
                if(rest.isEmpty())return true
                val second=Regex("^[+-]?(?:[0-9]+(?:[.,][0-9]*)?|[.,][0-9]*)").find(rest) ?: return false
                rest=rest.substring(second.range.last+1).trim()
            }
            return rest.isEmpty() || units.any { it.startsWith(MobileGrammar.unit(rest)) }
        }
        return text.length<=rule.optInt("max_length",500) && (!person || allows(text))
    }
    fun complete(raw:String):Boolean {
        val text=MobileGrammar.normalize(raw)
        if(text.isEmpty() || !allows(text))return false
        if(type=="date") {
            // Calendar checks and missing date components belong to final validation.
            if(Regex("(?:[0-9]{1,2}|[0-9]{4}|[0-9]{8})").matches(text))return true
            if(Regex("(?:[0-9]{1,2}[/.-][0-9]{1,2}(?:[/.-](?:[0-9]{2}|[0-9]{4}))?|[0-9]{4}[/.-][0-9]{1,2}(?:[/.-][0-9]{1,2})?)").matches(text.replace(" ","")))return true
            return MobileGrammar.parseDate(text)!=null || (text.any(Char::isLetter) && PostReadParser.date(text).let { it.day.toIntOrNull()!=null && it.month.toIntOrNull()!=null })
        }
        val parsed=grammar.parse(key,text,1.0)
        val issues=parsed.getJSONArray("issues")
        return (0 until issues.length()).all { issues.getString(it) in setOf(
            "OUTSIDE_OCR_SANITY_RANGE","OUTSIDE_TRANSCRIPTION_REVIEW_RANGE","INTEGER_REQUIRED") }
    }
    fun plausible(raw:String):Boolean {
        if(!complete(raw))return false
        if(date)return PostReadParser.date(raw).problems().values.none {
            it==com.sanad.app.domain.model.DatePartProblem.INVALID
        }
        val issues=grammar.parse(key,raw,1.0).getJSONArray("issues")
        // A review band is a warning heuristic, not proof that a rare but
        // physically possible value's correctly supported digits must change.
        return (0 until issues.length()).all { issues.getString(it)=="OUTSIDE_TRANSCRIPTION_REVIEW_RANGE" }
    }
    fun preservesDateParts(raw:String,candidate:String):Boolean {
        if(!date)return true
        val original=PostReadParser.date(raw);val result=PostReadParser.date(candidate)
        val compact=MobileGrammar.normalize(raw).replace(" ","")
        val digitGroups=Regex("[0-9]+").findAll(compact).map { it.value }.toList()
        // A lost separator can fuse day/month or month/year into a group too
        // long for one component. The year is already present in those glyphs;
        // treating it as absent would block recovery of the complete date.
        if(digitGroups.any { it.length>4 } && digitGroups.sumOf { it.length }>=6)
            return result.day.isNotBlank() && result.month.isNotBlank() && result.year.isNotBlank()
        if(compact.all(Char::isDigit) && compact.length>=5) {
            return result.day.isNotBlank() && result.month.isNotBlank() &&
                (result.year.isNotBlank()==(compact.length>=6))
        }
        return original.day.isNotBlank()==result.day.isNotBlank() &&
            original.month.isNotBlank()==result.month.isNotBlank() && original.year.isNotBlank()==result.year.isNotBlank()
    }
    fun searchPrefix(raw:String):Boolean {
        if(!prefix(raw))return false
        if(!date)return true
        val text=MobileGrammar.normalize(raw).replace(" ","")
        fun possible(part:String,range:IntRange,width:Int):Boolean {
            if(part.isEmpty())return true
            val n=part.toIntOrNull() ?: return false
            if(part.length>width)return false
            if(n in range)return true
            val factor=when(width-part.length) { 0->1;1->10;2->100;else->1000 }
            return n*factor<=range.last && n*factor+factor-1>=range.first
        }
        fun calendar(day:String,month:String,year:String):Boolean {
            if(!possible(day,1..31,2) || !possible(month,1..12,2) || !possible(year,1900..2100,4))return false
            val d=day.toIntOrNull();val m=month.toIntOrNull()
            return d==null || m==null || m !in 1..12 || d<=java.time.YearMonth.of(if(year.length==4)year.toInt() else 2000,m).lengthOfMonth()
        }
        if(text.all(Char::isDigit)) {
            fun section(start:Int,end:Int)=text.drop(start).take(end-start)
            return calendar(section(0,2),section(2,4),section(4,8)) ||
                calendar(section(6,8),section(4,6),section(0,4))
        }
        if(text.all { it.isDigit() || it in "/.-" }) {
            val p=text.split(Regex("[/.-]"));val yearFirst=p[0].length==4
            return if(yearFirst)calendar(p.getOrElse(2) { "" },p[1],p[0])
                else calendar(p[0],p[1],p.getOrElse(2) { "" })
        }
        return true
    }
    private fun datePrefix(text:String):Boolean {
        val compact=text.replace(" ","")
        if(compact.all(Char::isDigit))return compact.length<=8
        if(compact.all { it.isDigit() || it in "/.-" }) {
            val p=compact.split(Regex("[/.-]"))
            if(p.size !in 2..3 || p[0].length !in setOf(1,2,4))return false
            return p[1].length<=2 && (p.size<3 || p[2].length<=if(p[0].length==4)2 else 4)
        }
        val named=Regex("^[0-9]{1,2}\\s*([\\p{L}\\p{M}.]+)(?:\\s*[0-9]{0,4})?$").matchEntire(text) ?: return false
        val month=MobileGrammar.fold(named.groupValues[1]).trimEnd('.')
        return MONTHS.any { it.startsWith(month) }
    }
    private companion object {
        val MONTHS=("january janvier jan february fevrier feb fev fevr march mars mar april avril apr avr may mai june juin jun july juillet jul juil august aout aug september septembre sep sept october octobre oct november novembre nov december decembre dec يناير فبراير مارس ابريل مايو يونيو يوليو اغسطس سبتمبر اكتوبر نوفمبر ديسمبر").split(' ')
    }
    fun numericLiteralSlot(visual:String,offset:Int):Boolean {
        if(!numeric)return false
        // Unit suffix digits (e.g. x10^9/L or a misread kg suffix) are not value digits.
        for(i in visual.indices)if(visual[i].isLetter()) {
            val suffix=MobileGrammar.unit(visual.substring(i))
            if(suffix in units || suffix in unitFixes)return offset<i
        }
        return true
    }
}
