package com.sanad.app.infrastructure.ocr

/** Change the named constants here to select a reader for each form. */
internal object FormOcrConfig {
    enum class Engine { DAYONE, PP_OCR }
    enum class Profile { SPECIALISTS, FAST_CTC }
    data class Reader(val engine: Engine, val directory: String)

    val FORM_1 = Profile.FAST_CTC
    val FORM_2 = Profile.FAST_CTC
    val FORM_3 = Profile.FAST_CTC
    val FORM_4 = Profile.FAST_CTC
    val FORM_5 = Profile.FAST_CTC
    val FORM_6 = Profile.FAST_CTC
    val FORM_7 = Profile.FAST_CTC
    val FORM_8 = Profile.FAST_CTC
    const val FAST_LATIN_DIRECTORY = "models/ppocrv5_latin"
    const val FAST_NUMERIC_DIRECTORY = "models/ppocrv5_numeric"
    const val FAST_ARABIC_DIRECTORY = "models/ppocrv5_arabic"
    const val HANDWRITING_ARABIC_DIRECTORY = "models/ppocrv5_arabic_handwriting"
    const val NUMERIC_ARABIC_DIRECTORY = "models/ppocrv5_arabic_numeric"
    enum class ArabicModel(val directory: String) {
        ORIGINAL(FAST_ARABIC_DIRECTORY),
        HANDWRITING(HANDWRITING_ARABIC_DIRECTORY),
        NUMERIC(NUMERIC_ARABIC_DIRECTORY),
    }
    val ARABIC_FORM_1 = ArabicModel.HANDWRITING
    val ARABIC_FORM_2 = ArabicModel.NUMERIC
    val ARABIC_FORM_3 = ArabicModel.NUMERIC
    val ARABIC_FORM_4 = ArabicModel.ORIGINAL
    val ARABIC_FORM_5 = ArabicModel.ORIGINAL
    val ARABIC_FORM_6 = ArabicModel.ORIGINAL
    val ARABIC_FORM_7 = ArabicModel.ORIGINAL
    val ARABIC_FORM_8 = ArabicModel.NUMERIC
    val ARABIC_NUMERIC_READER = ArabicModel.NUMERIC
    // Form 1's long record identifier still uses its original numeric specialist.
    val ARABIC_FAST_NUMERIC_FORMS = setOf(
        "MotherHistory", "Pregnancy", "Delivery",
        "MotherEarlyPP", "NeonateEarlyPN",
        "MotherLatePP", "NeonateLatePN",
    )
    const val USE_COMPACT_ARABIC = true
    const val INVALID_NUMERIC_SPECIALIST_FALLBACK = true
    const val FAST_LATIN_NUMERICS = true
    // Qualified on 640 held-out dates and 576 numeric/date crops; extra samples separate
    // close/repeated digit strokes without changing the model input shape.
    const val LATIN_NUMERIC_HORIZONTAL_SCALE = 1.5
    // Bound slow autoregressive rereads; unresolved crops remain visible for review.
    // Enabled only after source-disjoint validation and a physical-phone gate.
    const val LATIN_HANDWRITING_SECOND_PASS = true
    const val LATIN_HANDWRITING_DIRECTORY = "models/pylaia_french_handwriting"
    const val MAX_LATIN_HANDWRITING_CROPS = 12
    const val LATIN_HANDWRITING_BUDGET_MS = 3000L
    private val quantityTokens=Regex("\\p{Nd}+")
    private fun coherentLatin(text:String):Boolean = text.any(Char::isLetter) && text.filter(Char::isLetter).all {
        Character.UnicodeScript.of(it.code)==Character.UnicodeScript.LATIN
    } && '\uFFFD' !in text
    fun attemptLatinHandwriting(original:PpOcrResult):Boolean = original.confidence<.85f && original.text.length>=2 && coherentLatin(original.text)
    fun useLatinHandwriting(original:PpOcrResult,candidate:PpOcrResult):Boolean = candidate.text!=original.text && attemptLatinHandwriting(original) &&
        candidate.confidence>=.95f && candidate.confidence>=original.confidence+.1f && coherentLatin(candidate.text) &&
        candidate.text.count(Char::isLetter)>=2 && candidate.text.length>=original.text.length*.6 && candidate.text.length<=original.text.length*1.6 &&
        quantityTokens.findAll(original.text).map { it.value }.toList()==quantityTokens.findAll(candidate.text).map { it.value }.toList()
    const val MAX_SPECIALIST_RETRIES = 2
    const val SPECIALIST_RETRY_BUDGET_MS = 8000L

    // Turning a digit stroke into a separator can make two different dates
    // plausible. Keep the existing bounded independent reread for such repairs.
    fun needsDateConfirmation(result:PpOcrResult):Boolean {
        val raw=result.unconstrainedText ?: return false
        if(raw.isBlank() || raw==result.text)return false
        return raw.count(Char::isDigit)!=result.text.count(Char::isDigit)
    }

    // A real unusual value must be flagged, not repeatedly reread until it looks normal.
    fun needsSpecialist(issues: List<String>): Boolean = issues.any {
        it !in setOf("INFERRED_UNIT_REQUIRES_REVIEW", "OUTSIDE_OCR_SANITY_RANGE", "OUTSIDE_TRANSCRIPTION_REVIEW_RANGE", "INCOMPLETE_DATE_REQUIRES_REVIEW", "AMBIGUOUS_CENTURY_REQUIRES_REVIEW")
    }

    fun isArabicDirectory(directory: String): Boolean = ArabicModel.entries.any { it.directory == directory }

    fun arabicModel(form: String): ArabicModel = when (form) {
        "RecordDetails" -> ARABIC_FORM_1
        "MotherHistory" -> ARABIC_FORM_2
        "Pregnancy" -> ARABIC_FORM_3
        "Delivery" -> ARABIC_FORM_4
        "MotherEarlyPP" -> ARABIC_FORM_5
        "NeonateEarlyPN" -> ARABIC_FORM_6
        "MotherLatePP" -> ARABIC_FORM_7
        "NeonateLatePN" -> ARABIC_FORM_8
        else -> error("Unknown OCR form: $form")
    }

    fun profile(form: String): Profile = when (form) {
        "RecordDetails" -> FORM_1
        "MotherHistory" -> FORM_2
        "Pregnancy" -> FORM_3
        "Delivery" -> FORM_4
        "MotherEarlyPP" -> FORM_5
        "NeonateEarlyPN" -> FORM_6
        "MotherLatePP" -> FORM_7
        "NeonateLatePN" -> FORM_8
        else -> error("Unknown OCR form: $form")
    }

    fun reader(form: String, route: String, specialistDirectory: String, numericalScript: String = "latin"): Reader {
        require(route in setOf("latin", "arabic", "numeric", "date"))
        return when {
            route == "arabic" && USE_COMPACT_ARABIC -> Reader(Engine.PP_OCR, arabicModel(form).directory)
            route in setOf("numeric", "date") && numericalScript == "arabic" ->
                if (form in ARABIC_FAST_NUMERIC_FORMS) Reader(Engine.PP_OCR, ARABIC_NUMERIC_READER.directory)
                else Reader(Engine.DAYONE, specialistDirectory)
            route in setOf("numeric", "date") && FAST_LATIN_NUMERICS ->
                Reader(Engine.PP_OCR, FAST_NUMERIC_DIRECTORY)
            route != "arabic" && profile(form) == Profile.FAST_CTC -> Reader(Engine.PP_OCR, FAST_LATIN_DIRECTORY)
            else -> Reader(Engine.DAYONE, specialistDirectory)
        }
    }
}
