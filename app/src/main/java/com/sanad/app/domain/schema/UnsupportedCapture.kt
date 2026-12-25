package com.sanad.app.domain.schema

/** Fields intentionally skipped until their capture geometry/model support is validated. */
object UnsupportedCapture {
    val fields = setOf(
        // TODO(capture): validate MotherHistory.MotherHistoryPregnancyAnomaly[0].other_description before enabling automatic extraction.
        "MotherHistory.MotherHistoryPregnancyAnomaly[0].other_description",
        // TODO(capture): validate MotherHistory.MotherHistoryPregnancyAnomaly[1].other_description before enabling automatic extraction.
        "MotherHistory.MotherHistoryPregnancyAnomaly[1].other_description",
        // TODO(capture): validate MotherHistory.MotherHistoryPregnancyAnomaly[2].other_description before enabling automatic extraction.
        "MotherHistory.MotherHistoryPregnancyAnomaly[2].other_description",
        // TODO(capture): validate NeonateEarlyPN.danger_signs_other before enabling automatic extraction.
        "NeonateEarlyPN.danger_signs_other",
        // TODO(capture): validate NeonateEarlyPN.trauma_or_malformations_other before enabling automatic extraction.
        "NeonateEarlyPN.trauma_or_malformations_other",
        // TODO(capture): validate NeonateEarlyPN.advice_given before enabling automatic extraction.
        "NeonateEarlyPN.advice_given",
        // TODO(capture): validate NeonateLatePN.danger_signs_other before enabling automatic extraction.
        "NeonateLatePN.danger_signs_other",
        // TODO(capture): validate NeonateLatePN.trauma_or_malformations_other before enabling automatic extraction.
        "NeonateLatePN.trauma_or_malformations_other",
        // TODO(capture): validate NeonateLatePN.advice_given before enabling automatic extraction.
        "NeonateLatePN.advice_given",
    )
}
