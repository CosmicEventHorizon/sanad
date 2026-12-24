package com.sanad.app.infrastructure.ocr

/** Change the named constants here to select a reader for each form. */
internal object FormOcrConfig {
    enum class Engine { DAYONE, PP_OCR }
    enum class Profile { SPECIALISTS, FAST_CTC }
    data class Reader(val engine: Engine, val directory: String)

    val FORM_1 = Profile.SPECIALISTS
    val FORM_2 = Profile.FAST_CTC
    val FORM_3 = Profile.FAST_CTC
    val FORM_4 = Profile.SPECIALISTS
    val FORM_5 = Profile.SPECIALISTS
    val FORM_6 = Profile.FAST_CTC
    val FORM_7 = Profile.SPECIALISTS
    val FORM_8 = Profile.FAST_CTC
    const val FAST_LATIN_DIRECTORY = "models/ppocrv5_latin"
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

    // A real unusual value must be flagged, not repeatedly reread until it looks normal.
    fun needsSpecialist(issues: List<String>): Boolean = issues.any {
        it !in setOf("INFERRED_UNIT_REQUIRES_REVIEW", "OUTSIDE_OCR_SANITY_RANGE", "OUTSIDE_TRANSCRIPTION_REVIEW_RANGE")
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
            route in setOf("numeric", "date") && FAST_LATIN_NUMERICS && form != "RecordDetails" ->
                Reader(Engine.PP_OCR, FAST_LATIN_DIRECTORY)
            route != "arabic" && profile(form) == Profile.FAST_CTC -> Reader(Engine.PP_OCR, FAST_LATIN_DIRECTORY)
            else -> Reader(Engine.DAYONE, specialistDirectory)
        }
    }
}
