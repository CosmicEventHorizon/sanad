package com.sanad.app.infrastructure.ocr

/** Alternative CTC path through schema characters, retaining the original read. */
internal object NumericCtcConstraint {
    private val decoder=LatinCtcDecoder(null)
    fun alternative(raw: PpOcrResult,values: FloatArray,timeSteps: Int,dictionary: List<String>,alphabet: String,transform:(String)->String={it},valid: (String)->Boolean): PpOcrResult? {
        val confusable=raw.text.trim().let { it.length in 1..2 && it.all { c->c in "OoIlSZ" } }
        if((raw.text.none(Char::isDigit) && !confusable) || valid(raw.text))return null
        val allowed=alphabet.toSet()
        val protected=values.copyOf()
        // A schema may resolve uncertain character paths, but cannot erase a
        // digit strongly supported by the original model output.
        for(t in 0 until timeSteps) {
            val offset=t*dictionary.size
            val best=dictionary.indices.maxBy { values[offset+it] }
            if(values[offset+best]>=.95f && dictionary[best].isNotEmpty() && dictionary[best].all(Char::isDigit)) {
                for(c in dictionary.indices)if(c!=best)protected[offset+c]=0f
            }
        }
        val result=decoder.decode(protected,timeSteps,dictionary,raw,weight=0.0,alphabet=allowed,valid=valid,preserveNumbers=false,transform=transform)
        return result.takeIf { it.text!=raw.text }
    }
}
