package com.sanad.app.infrastructure.ocr

import com.sanad.app.domain.model.DateParts
import com.sanad.app.domain.model.RecognizedField
import com.sanad.app.domain.schema.SchemaFields
import com.sanad.app.infrastructure.ocr.dayone.MobileGrammar
import java.text.Normalizer
import java.util.Locale

/** Deterministic, schema-aware cleanup. No spelling correction or guessed values. */
object PostReadParser {
    private val words=Regex("[\\p{L}\\p{M}\\p{N}]+")
    private val abbreviations=listOf("RAS","HTA","VIH","HIV","VHB","VHC","HBsAg","BCG","VAT","TVA","DDR","DPA",
        "CIN","CHU","CHR","CHP","CSC","CSU","CSCA","CSUA","SF","DR","IDE","IUD","DIU","NFS","ECG","ORL",
        "IV","IM","UI","TA","SA","NN","MGG","Rh","IgG","IgM","IgE","N","V","X")
        .associateBy { it.lowercase(Locale.ROOT) } + mapOf("mg" to "mg","ml" to "mL","dl" to "dL","mmhg" to "mmHg",
            "kg" to "kg","g" to "g","cm" to "cm","mm" to "mm")
    private val connectors=setOf("de","du","des","la","le","les","et","d","el","al","ben","bint")

    fun whitespace(raw:String):String = Normalizer.normalize(raw,Normalizer.Form.NFKC)
        .replace(Regex("[\\u200B\\u200E\\u200F\\uFEFF]"),"")
        .replace(Regex("[\\s\\p{Z}]+")," ").trim()

    fun digits(raw:String):String=raw.map { c->Character.digit(c,10).takeIf { it>=0 }?.let { ('0'.code+it).toChar() } ?: c }.joinToString("")
    fun identifier(raw:String)=digits(whitespace(raw)).uppercase(Locale.ROOT)

    fun name(raw:String):String {
        val text=whitespace(raw)
        return words.replace(text) { match->
            val word=match.value;val lower=word.lowercase(Locale.ROOT)
            when {
                word.any(Char::isDigit) -> word
                lower in abbreviations -> abbreviations.getValue(lower)
                match.range.first>0 && lower in connectors -> lower
                Regex("[A-Z][a-z]+(?:[A-Z][a-z]+)+").matches(word) -> word
                else -> lower.replaceFirstChar { it.titlecase(Locale.ROOT) }
            }
        }
    }

    fun sentence(raw:String):String {
        val text=whitespace(raw)
        var start=true;var end=0
        return words.replace(text) { match->
            val gap=text.substring(end,match.range.first)
            if(gap.any { it in ".!?؟" }) {
                // Decimal points and abbreviations inside numeric codes are not sentences.
                if(!(end>0 && text[end-1].isDigit() && match.value.first().isDigit()))start=true
            }
            val word=match.value;val lower=word.lowercase(Locale.ROOT)
            val result=when {
                word.any(Char::isDigit) -> word
                lower in abbreviations -> abbreviations.getValue(lower)
                start -> lower.replaceFirstChar { it.titlecase(Locale.ROOT) }
                else -> lower
            }
            if(word.any(Char::isLetter))start=false
            end=match.range.last+1
            result
        }
    }

    fun date(raw:String):DateParts {
        val text=digits(whitespace(raw)).replace(Regex("^(?:le|on|date\\s*:)\\s+",RegexOption.IGNORE_CASE),"")
        if(text.isBlank())return DateParts()
        MobileGrammar.parseDate(text)?.let { iso->val p=iso.split('-');return DateParts(p[2],p[1],p[0]) }
        val named=Regex("^(\\d{1,2})\\s*([\\p{L}\\p{M}.]+)(?:\\s*(\\d{2,4}))?$").matchEntire(text)
        if(named!=null) {
            val label=MobileGrammar.fold(named.groupValues[2]).trimEnd('.')
            val months=listOf("january janvier يناير jan","february fevrier فبراير feb fev fevr","march mars مارس mar",
                "april avril ابريل apr avr","may mai مايو","june juin يونيو jun","july juillet يوليو jul juil",
                "august aout اغسطس aug","september septembre سبتمبر sep sept","october octobre اكتوبر oct",
                "november novembre نوفمبر nov","december decembre ديسمبر dec")
            val month=months.indexOfFirst { label in it.split(' ') }
            if(month>=0)return DateParts(named.groupValues[1],"%02d".format(Locale.ROOT,month+1),named.groupValues[3])
        }
        val compact=Regex("\\d{8}").matches(text)
        if(compact) {
            val y=text.take(4).toInt()
            return if(y in 1900..2100)DateParts(text.takeLast(2),text.substring(4,6),text.take(4))
                else DateParts(text.take(2),text.substring(2,4),text.takeLast(4))
        }
        val parts=text.split(Regex("\\s*[/.-]\\s*|\\s+"))
        if(parts.size in 2..3) {
            if(parts.size==2 && parts[0].length==4)return DateParts(month=parts[1],year=parts[0])
            if(parts.size==2 && parts[1].length==4)return DateParts(month=parts[0],year=parts[1])
            if(parts[0].length==4 && parts.size==3)return DateParts(parts[2],parts[1],parts[0])
            return DateParts(parts[0],parts[1],parts.getOrElse(2) { "" })
        }
        return if(Regex("\\d{4}").matches(text))DateParts(year=text) else DateParts(day=text)
    }

    fun normalize(form:String,key:String,raw:String):String {
        val text=whitespace(raw)
        if(text.isBlank())return ""
        val base=key.substringAfterLast('.')
        val type=if(key=="date_of_birth")"DATE" else SchemaFields.types[form]?.get(key)
        return when(type) {
            "DATE" -> date(text).value()
            "INTEGER","REAL","BOOLEAN","ENUM" -> FormFieldValidation.check(form,key,digits(text)).let {
                // Character substitutions belong to the probability decoder.
                // This string-only pass converts observed units, never guesses them.
                if("INFERRED_UNIT_REQUIRES_REVIEW" in it.issues)text else it.value
            }
            else -> when {
                base=="cin" || base=="form_number" -> identifier(text)
                base=="phone" -> digits(text)
                base.contains("name") || base in setOf("region","province","address") -> name(text)
                text.length==1 -> text.uppercase(Locale.ROOT)
                else -> sentence(text)
            }
        }
    }

    fun fields(form:String,fields:List<RecognizedField>)=fields.map { it.copy(value=normalize(form,it.key,it.value)) }
}
