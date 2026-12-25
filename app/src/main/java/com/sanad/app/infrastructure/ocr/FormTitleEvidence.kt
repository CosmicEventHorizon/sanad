package com.sanad.app.infrastructure.ocr

import org.json.JSONObject
import java.text.Normalizer
import java.util.Locale
import kotlin.math.exp
import kotlin.math.ln
import kotlin.math.max

internal data class TitleWitness(val text: String, val detectorConfidence: Float, val ocrConfidence: Float)
internal data class TitleMatch(val family: String, val supportedForms: Set<String>, val quality: Double,
                              val contradictory: Boolean, val observed: Map<String, String>)
internal data class FormTitleDecision(val form: String, val confidence: Float, val baselineForm: String,
    val reason: String, val needsReview: Boolean, val scores: Map<String, Float>,
    val witnesses: List<Pair<TitleWitness, TitleMatch>>, val effectiveSupportedForms: Set<String> = emptySet())

/** Matches printed heading words. No page coordinates or handwritten field values. */
internal class FormTitleEvidence(private val config: JSONObject) {
    private val tokenThreshold = config.getDouble("minimum_token_similarity")
    fun match(text: String): TitleMatch? {
        val tokens = normalize(text).split(' ').filter(String::isNotEmpty)
        fun score(word: String) = tokens.maxOfOrNull { similarity(word, it) } ?: 0.0
        val families = config.getJSONArray("families")
        val matches = mutableListOf<TitleMatch>()
        for (index in 0 until families.length()) {
            val family = families.getJSONObject(index)
            val excluded=family.optJSONArray("excluded_tokens")
            if(excluded!=null && (0 until excluded.length()).any { score(excluded.getString(it))>=tokenThreshold })continue
            val groups = family.getJSONArray("keyword_groups")
            var quality = 0.0
            for (group in 0 until groups.length()) {
                val words = groups.getJSONArray(group)
                val values = (0 until words.length()).map { score(words.getString(it)) }
                if (values.isNotEmpty() && values.all { it >= tokenThreshold })
                    quality = max(quality, values.average())
            }
            if (quality < config.getDouble("minimum_identity_similarity")) continue
            val observed = linkedMapOf<String, String>()
            var contradictory = false
            for (dimension in listOf("phases", "roles")) {
                val options = family.optJSONObject(dimension) ?: continue
                val found = options.keys().asSequence().mapNotNull { key ->
                    val words = options.getJSONArray(key)
                    val value = (0 until words.length()).maxOfOrNull { score(words.getString(it)) } ?: 0.0
                    if (value >= tokenThreshold) key to value else null
                }.toList()
                if (found.size > 1) contradictory = true
                if (found.size == 1) {
                    observed[dimension.dropLast(1)] = found[0].first
                    quality *= found[0].second
                }
            }
            val forms = family.getJSONArray("forms")
            val supported = (0 until forms.length()).map(forms::getJSONObject).filter { form ->
                observed.all { (key, value) -> form.optString(key) == value }
            }.map { it.getString("id") }.toSet()
            matches += TitleMatch(family.getString("id"), supported, quality, contradictory, observed)
        }
        return matches.singleOrNull()
    }

    fun fuse(classifier: Map<String, Float>, witnesses: List<TitleWitness>): FormTitleDecision {
        require(classifier.size >= 2 && classifier.values.all { it.isFinite() && it >= 0f })
        val original = classifier.maxBy { it.value }.key
        var contradictory = false
        val accepted = witnesses.mapNotNull { witness ->
            val match = match(witness.text) ?: return@mapNotNull null
            if (!witness.detectorConfidence.isFinite() || !witness.ocrConfidence.isFinite() ||
                witness.detectorConfidence < config.getDouble("minimum_detection_confidence") ||
                witness.ocrConfidence < config.getDouble("minimum_ocr_confidence")) return@mapNotNull null
            if (match.contradictory) { contradictory = true; return@mapNotNull null }
            witness to match
        }.sortedByDescending { (witness, match) -> match.quality * witness.detectorConfidence * witness.ocrConfidence }
        for (i in accepted.indices) for (j in i+1 until accepted.size) {
            if (accepted[i].second.supportedForms.intersect(accepted[j].second.supportedForms).isEmpty()) contradictory = true
        }
        if (contradictory || accepted.isEmpty()) return FormTitleDecision(original, classifier.getValue(original), original,
            if (contradictory) "conflicting_titles" else "classifier_only",
            true, classifier, accepted)
        // Re-reading a crop is correlated evidence, never an additional vote.
        fun reliability(pair:Pair<TitleWitness,TitleMatch>)=pair.second.quality*pair.first.detectorConfidence*pair.first.ocrConfidence
        val active=accepted.filter { reliability(it)>=reliability(accepted.first())*config.getDouble("relative_support_minimum") }
        val support=active.map { it.second.supportedForms }.reduce { first,second->first.intersect(second) }
        if(support.isEmpty())return FormTitleDecision(original,classifier.getValue(original),original,
            "conflicting_titles",true,classifier,accepted)
        val strength = config.getDouble("evidence_weight") * active.minOf(::reliability)
        val retained=1.0-config.getDouble("prior_floor")*classifier.size
        require(retained>0.0)
        val logScores = classifier.mapValues { (form, probability) ->
            ln(config.getDouble("prior_floor")+retained*probability) + strength * ln(
                config.getDouble(if (form in support) "supported_likelihood" else "unsupported_likelihood"))
        }
        val maximum = logScores.values.max()
        val unnormalized = logScores.mapValues { exp(it.value - maximum) }
        val total = unnormalized.values.sum()
        val scores = unnormalized.mapValues { (it.value / total).toFloat() }
        val ordered = scores.entries.sortedByDescending { it.value }
        val form = ordered.first().key
        val disagreement=original !in support
        val reason=when {
            form!=original -> "title_corrected_classifier"
            disagreement -> "unresolved_title_disagreement"
            support.size>1 -> "partial_title_support"
            else -> "classifier_and_title_agree"
        }
        return FormTitleDecision(form, scores.getValue(form), original,
            reason,
            disagreement || support.size>1 || ordered[0].value < .65f || ordered[0].value - ordered[1].value < .2f,
            scores, accepted,support)
    }

    companion object {
        fun normalize(text: String): String = Normalizer.normalize(text, Normalizer.Form.NFKD)
            .lowercase(Locale.ROOT).replace(Regex("\\p{M}+"), "").replace(Regex("[^a-z0-9]+"), " ").trim()
        private fun similarity(first: String, second: String): Double {
            if (first == second) return 1.0
            if (minOf(first.length, second.length) < 4) return 0.0
            var previous = IntArray(second.length+1) { it }
            first.forEachIndexed { index, a ->
                val row = IntArray(second.length+1); row[0] = index+1
                second.forEachIndexed { column, b -> row[column+1] = minOf(row[column]+1, previous[column+1]+1, previous[column]+if (a == b) 0 else 1) }
                previous = row
            }
            return 1.0 - previous.last().toDouble()/maxOf(first.length, second.length)
        }
    }
}
