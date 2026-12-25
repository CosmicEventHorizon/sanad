package com.sanad.app.infrastructure.ocr

import kotlin.math.exp
import kotlin.math.ln

/** Pick model-supported alternatives for observed glyph slots; never synthesize a word. */
internal object FieldCtcDecoder {
    private data class Slot(val token:Int,var peak:Int,var probability:Float,val offset:Int)
    private data class Candidate(val text:String,val score:Double)
    fun alternative(raw:PpOcrResult,values:FloatArray,timeSteps:Int,dictionary:List<String>,
                    grammar:CtcFieldGrammar,transform:(String)->String={it}):PpOcrResult? {
        if(raw.text.isBlank() || grammar.complete(raw.text))return null
        require(values.size==timeSteps*dictionary.size)
        val slots=mutableListOf<Slot>();var previous=-1;var offset=0
        for(t in 0 until timeSteps) {
            val base=t*dictionary.size
            val best=dictionary.indices.maxBy { values[base+it] }
            if(best!=0) {
                if(best!=previous) {
                    slots+=Slot(best,t,values[base+best],offset);offset+=dictionary[best].length
                } else if(values[base+best]>slots.last().probability) {
                    slots.last().peak=t;slots.last().probability=values[base+best]
                }
            }
            previous=best
        }
        if(slots.isEmpty())return null
        val visual=slots.joinToString("") { dictionary[it.token] }
        var beams=listOf(Candidate("",0.0))
        for(slot in slots) {
            val base=slot.peak*dictionary.size;val original=dictionary[slot.token]
            val protect=!grammar.date && grammar.numericLiteralSlot(visual,slot.offset) && original.all(Char::isDigit) && slot.probability>=.95f
            val tokens=if(protect)listOf(slot.token) else dictionary.indices.filter {
                it!=0 && values[base+it]>0f && grammar.allows(dictionary[it])
            }.sortedByDescending { values[base+it] }
            val next=mutableListOf<Candidate>()
            for(beam in beams) {
                // Date OCR can emit an extra glyph beside a separator. Removing
                // it is permitted only when the model gives blank positive support.
                if(grammar.date && values[base]>0f)next+=Candidate(beam.text,beam.score+ln(values[base].toDouble()))
                var accepted=0
                for(token in tokens) {
                    val text=beam.text+dictionary[token]
                    if(!grammar.prefix(transform(text)))continue
                    next+=Candidate(text,beam.score+ln(values[base+token].toDouble()))
                    if(++accepted>=12)break
                }
            }
            beams=next.sortedByDescending { it.score }.distinctBy { it.text }.take(32)
            if(beams.isEmpty())return null
        }
        val chosen=beams.map { it to transform(it.text.trim()) }.filter { grammar.complete(it.second) }
            .maxByOrNull { it.first.score } ?: return null
        if(chosen.second==raw.text)return null
        // Scores are retained for diagnosis, not used to flag a plausible final value.
        val support=exp(chosen.first.score/slots.size).toFloat()
        return PpOcrResult(chosen.second,minOf(raw.confidence,support),raw.unconstrainedText ?: raw.text)
    }
}
