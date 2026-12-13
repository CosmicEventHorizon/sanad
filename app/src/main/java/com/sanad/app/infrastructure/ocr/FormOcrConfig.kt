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
        "identification_and_history", "current_pregnancy", "labor_and_delivery",
        "early_postpartum_mother", "early_postnatal_newborn",
        "late_postpartum_mother", "late_postnatal_newborn",
    )
    const val USE_COMPACT_ARABIC = true
    const val INVALID_NUMERIC_SPECIALIST_FALLBACK = true
    const val USE_PAGE_SCRIPT_CONTEXT = true

    fun needsSpecialist(issues: List<String>): Boolean = issues.any { it != "INFERRED_UNIT_REQUIRES_REVIEW" }

    fun isArabicDirectory(directory: String): Boolean = ArabicModel.entries.any { it.directory == directory }

    fun arabicModel(form: String): ArabicModel = when (form) {
        "pregnancy_monitoring" -> ARABIC_FORM_1
        "identification_and_history" -> ARABIC_FORM_2
        "current_pregnancy" -> ARABIC_FORM_3
        "labor_and_delivery" -> ARABIC_FORM_4
        "early_postpartum_mother" -> ARABIC_FORM_5
        "early_postnatal_newborn" -> ARABIC_FORM_6
        "late_postpartum_mother" -> ARABIC_FORM_7
        "late_postnatal_newborn" -> ARABIC_FORM_8
        else -> error("Unknown OCR form: $form")
    }

    fun profile(form: String): Profile = when (form) {
        "pregnancy_monitoring" -> FORM_1
        "identification_and_history" -> FORM_2
        "current_pregnancy" -> FORM_3
        "labor_and_delivery" -> FORM_4
        "early_postpartum_mother" -> FORM_5
        "early_postnatal_newborn" -> FORM_6
        "late_postpartum_mother" -> FORM_7
        "late_postnatal_newborn" -> FORM_8
        else -> error("Unknown OCR form: $form")
    }

    fun reader(form: String, route: String, specialistDirectory: String, numericalScript: String = "latin"): Reader {
        require(route in setOf("latin", "arabic", "numeric", "date"))
        return when {
            route == "arabic" && USE_COMPACT_ARABIC -> Reader(Engine.PP_OCR, arabicModel(form).directory)
            route in setOf("numeric", "date") && numericalScript == "arabic" ->
                if (form in ARABIC_FAST_NUMERIC_FORMS) Reader(Engine.PP_OCR, ARABIC_NUMERIC_READER.directory)
                else Reader(Engine.DAYONE, specialistDirectory)
            route != "arabic" && profile(form) == Profile.FAST_CTC -> Reader(Engine.PP_OCR, FAST_LATIN_DIRECTORY)
            else -> Reader(Engine.DAYONE, specialistDirectory)
        }
    }
}
