package com.sanad.app.infrastructure.ocr

import org.json.JSONObject
import java.util.Locale
import kotlin.math.*

/** Open CTC path decoding. The prior scores any string; it contains no field answers. */
internal class LatinCtcDecoder(artifact: JSONObject?) {
    companion object {
        private val numericTokens=Regex("(?<![\\p{L}\\p{N}])\\p{Nd}+(?:[.,/\\-]\\p{Nd}+)*(?![\\p{L}\\p{N}])")
        fun preservesNumbers(raw: String,candidate: String)=numericTokens.findAll(raw).map { it.value }.toList()==numericTokens.findAll(candidate).map { it.value }.toList()
    }
    private data class Counts(val values: Map<String,Int>,val total: Int,val types: Int)
    private val order=artifact?.getInt("order") ?: 1
    private val counts=artifact?.getJSONObject("counts")?.let { all->all.keys().asSequence().associateWith { key->
        val row=all.getJSONObject(key);val values=row.keys().asSequence().associateWith { row.getInt(it) }
        Counts(values,values.values.sum(),values.size)
    } } ?: mapOf("" to Counts(emptyMap(),0,0))
    private val alphabet=counts.getValue("").types
    private val probabilities=object: LinkedHashMap<Pair<String,String>,Double>(4096,.75f,true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<Pair<String,String>,Double>?)=size>65536
    }
    private fun logProbability(context: String,character: String): Double {
        val key=context to character
        probabilities[key]?.let { return it }
        fun probability(ctx: String): Double {
            val row=counts[ctx]
            if(ctx.isEmpty())return ((row?.values?.get(character) ?: 0)+.25)/((row?.total ?: 0)+.25*(alphabet+1))
            if(row==null || row.total==0)return probability(ctx.drop(1))
            return (row.values[character] ?: 0).toDouble()/(row.total+row.types)+row.types.toDouble()/(row.total+row.types)*probability(ctx.drop(1))
        }
        return ln(max(1e-7,probability(context))).also { probabilities[key]=it }
    }
    private data class Prefix(val id: Int,val token: Int,val text: String,val context: String,val prior: Double,val permitted:Boolean=true)
    private data class Beam(val prefix: Prefix,var blank: Double=Double.NEGATIVE_INFINITY,var nonblank: Double=Double.NEGATIVE_INFINITY)
    private fun logadd(a: Double,b: Double): Double {
        if(a==Double.NEGATIVE_INFINITY)return b
        if(b==Double.NEGATIVE_INFINITY)return a
        val high=max(a,b);return high+ln1p(exp(min(a,b)-high))
    }

    fun decode(values: FloatArray,timeSteps: Int,dictionary: List<String>,raw: PpOcrResult,weight: Double=.2,
               alphabet: Set<Char>?=null,valid: ((String)->Boolean)?=null,preserveNumbers: Boolean=true,
               transform: (String)->String={it},prefixValid:((String)->Boolean)?=null,
               maxPathLoss:Double=4.6,beamWidth:Int=8,tokenLimit:Int=8,skipConfidentBlanks:Boolean=true): PpOcrResult {
        val classes=dictionary.size;var nextId=1
        val root=Prefix(0,-1,"","\u0002".repeat(order-1),0.0)
        var beams=listOf(Beam(root,0.0))
        val prefixes=HashMap<Long,Prefix>()
        var greedyScore=0.0
        fun extend(parent: Prefix,token: Int): Prefix {
            val key=(parent.id.toLong() shl 32) or token.toLong()
            return prefixes.getOrPut(key) {
                var context=parent.context;var prior=parent.prior
                if(weight>0)for(character in dictionary[token].lowercase(Locale.ROOT)) {
                    prior+=logProbability(context,character.toString())+1.5
                    context=(context+character).takeLast(order-1)
                }
                val text=parent.text+dictionary[token]
                Prefix(nextId++,token,text,context,prior,prefixValid?.invoke(transform(text)) ?: true)
            }
        }
        for(t in 0 until timeSteps) {
            val offset=t*classes;val best=IntArray(minOf(tokenLimit,classes)) { -1 }
            if((values[offset]==1f && (1 until classes).none { values[offset+it]>0f }) || (skipConfidentBlanks && values[offset]>.9995f)) {
                val blank=ln(values[offset].toDouble());greedyScore+=blank
                beams=beams.map { Beam(it.prefix,logadd(it.blank,it.nonblank)+blank) }
                continue
            }
            val scores=FloatArray(best.size) { -1f }
            // The calendar search considers every supported allowed token. It
            // needs no sorting/truncation before the prefix beam ranks paths.
            val all=if(tokenLimit==0)ArrayList<Int>() else null
            var maximum=1e-30
            for(token in 0 until classes) {
                maximum=max(maximum,values[offset+token].toDouble())
                if(token!=0 && alphabet!=null && dictionary[token].any { it !in alphabet })continue
                val p=values[offset+token]
                if(p<=0f)continue
                if(all!=null) { all+=token;continue }
                if(p<=scores.last())continue
                var i=scores.lastIndex
                while(i>0 && p>scores[i-1]) { scores[i]=scores[i-1];best[i]=best[i-1];i-- }
                scores[i]=p;best[i]=token
            }
            greedyScore+=ln(maximum)
            val tokens=((all ?: best.filter { it>=0 })+0).distinct()
            val logs=tokens.associateWith { if(values[offset+it]>0f)ln(values[offset+it].toDouble()) else Double.NEGATIVE_INFINITY }
            val next=HashMap<Int,Beam>()
            fun add(prefix: Prefix,blank: Double=Double.NEGATIVE_INFINITY,nonblank: Double=Double.NEGATIVE_INFINITY) {
                if(!prefix.permitted)return
                val beam=next.getOrPut(prefix.id){Beam(prefix)}
                beam.blank=logadd(beam.blank,blank);beam.nonblank=logadd(beam.nonblank,nonblank)
            }
            for(beam in beams) {
                val prefix=beam.prefix;val total=logadd(beam.blank,beam.nonblank)
                add(prefix,blank=total+logs.getValue(0))
                for(token in tokens) {
                    if(token==0)continue
                    val probability=logs.getValue(token)
                    if(token==prefix.token) {
                        add(prefix,nonblank=beam.nonblank+probability)
                        add(extend(prefix,token),nonblank=beam.blank+probability)
                    } else add(extend(prefix,token),nonblank=total+probability)
                }
            }
            beams=next.values.sortedByDescending { logadd(it.blank,it.nonblank)+weight*it.prefix.prior }.take(beamWidth)
        }
        val chosen=beams.map { it to transform(it.prefix.text.trim()) }.filter { (beam,text)->logadd(beam.blank,beam.nonblank)>Double.NEGATIVE_INFINITY && logadd(beam.blank,beam.nonblank)>=greedyScore-maxPathLoss &&
            (!preserveNumbers || preservesNumbers(raw.text,text)) && (valid==null || valid(text)) }
            .maxByOrNull { (beam,_)->logadd(beam.blank,beam.nonblank)+weight*beam.prefix.prior }
        val text=chosen?.second.orEmpty()
        val support=chosen?.first?.let { exp((logadd(it.blank,it.nonblank)-greedyScore)/max(1,text.length)).toFloat() } ?: 0f
        return if(text.isBlank() || text==raw.text)raw else PpOcrResult(text,minOf(.65f,raw.confidence,support),raw.text)
    }
}
