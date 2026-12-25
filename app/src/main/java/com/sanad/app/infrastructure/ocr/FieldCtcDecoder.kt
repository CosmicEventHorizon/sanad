package com.sanad.app.infrastructure.ocr

import kotlin.math.exp
import kotlin.math.ln

/** Pick model-supported alternatives for observed glyph slots; never synthesize a word. */
internal object FieldCtcDecoder {
    private val dateDecoder=LatinCtcDecoder(null)
    private data class Slot(val token:Int,var peak:Int,var probability:Float,val offset:Int)
    private data class Candidate(val text:String,val score:Double)
    fun alternative(raw:PpOcrResult,values:FloatArray,timeSteps:Int,dictionary:List<String>,
                    grammar:CtcFieldGrammar,transform:(String)->String={it}):PpOcrResult? {
        if(raw.text.isBlank() || grammar.plausible(raw.text))return null
        require(values.size==timeSteps*dictionary.size)
        if(grammar.date) {
            val alphabet=dictionary.filter(grammar::allows).joinToString("")
            val valid:(String)->Boolean={ grammar.plausible(it) && grammar.preservesDateParts(raw.text,it) }
            // Prefer the open sequence interpretation when it already forms a
            // plausible date. Calendar constraints must not displace a valid
            // repeated-digit sequence with another merely valid date.
            val sequence=dateDecoder.decode(values,timeSteps,dictionary,raw,weight=0.0,
                preserveNumbers=false,transform=transform)
            if(valid(sequence.text) && sequence.text!=raw.text)return sequence
            // Recover separators/repeats around strong digit evidence first.
            // If this yields nothing plausible, the unrestricted search below
            // can still use a 1% alternative to fix an impossible digit.
            NumericCtcConstraint.alternative(raw,values,timeSteps,dictionary,alphabet,transform,valid)?.let { return it }
            // A full CTC path sums blank/repeated-token alignments. Picking one
            // frame per glyph can lose a repeated month digit (11 -> 01).
            return dateDecoder.decode(values,timeSteps,dictionary,raw,weight=0.0,alphabet=alphabet.toSet(),
                valid=valid,preserveNumbers=false,
                transform=transform,prefixValid=grammar::searchPrefix,
                maxPathLoss=Double.POSITIVE_INFINITY,beamWidth=16,tokenLimit=0,skipConfidentBlanks=false)
                .takeIf { it.text!=raw.text }
        }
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
        var beams=listOf(Candidate("",0.0))
        for(slot in slots) {
            val base=slot.peak*dictionary.size
            val tokens=dictionary.indices.filter {
                it!=0 && values[base+it]>0f && grammar.allows(dictionary[it])
            }.sortedByDescending { values[base+it] }
            val next=mutableListOf<Candidate>()
            for(beam in beams) {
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
        val candidates=beams.map { it to transform(it.text.trim()) }.filter { grammar.complete(it.second) }
        val plausible=candidates.filter { grammar.plausible(it.second) }
        // If a format-valid unusual value has no better supported interpretation,
        // retain it for final review rather than substitute a different outlier.
        if(plausible.isEmpty() && grammar.complete(raw.text))return null
        val chosen=(plausible.ifEmpty { candidates }).maxByOrNull { it.first.score } ?: return null
        if(chosen.second==raw.text)return null
        // Scores are retained for diagnosis, not used to flag a plausible final value.
        val support=exp(chosen.first.score/slots.size).toFloat()
        return PpOcrResult(chosen.second,minOf(raw.confidence,support),raw.unconstrainedText ?: raw.text)
    }
}
