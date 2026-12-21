package com.sanad.app.domain.schema

/** Fields intentionally skipped until their capture geometry/model support is validated. */
object UnsupportedCapture {
    val fields = setOf(
        // TODO(capture): validate RecordDetails.parturient_name before enabling automatic extraction.
        "RecordDetails.parturient_name",
        // TODO(capture): validate MotherHistory.cin before enabling automatic extraction.
        "MotherHistory.cin",
        // TODO(capture): validate MotherHistory.address before enabling automatic extraction.
        "MotherHistory.address",
        // TODO(capture): validate MotherHistory.phone before enabling automatic extraction.
        "MotherHistory.phone",
        // TODO(capture): validate MotherHistory.spouse_name before enabling automatic extraction.
        "MotherHistory.spouse_name",
        // TODO(capture): validate MotherHistory.MotherHistoryPregnancyAnomaly[0].other_description before enabling automatic extraction.
        "MotherHistory.MotherHistoryPregnancyAnomaly[0].other_description",
        // TODO(capture): validate MotherHistory.MotherHistoryPregnancyAnomaly[1].other_description before enabling automatic extraction.
        "MotherHistory.MotherHistoryPregnancyAnomaly[1].other_description",
        // TODO(capture): validate MotherHistory.MotherHistoryPregnancyAnomaly[2].other_description before enabling automatic extraction.
        "MotherHistory.MotherHistoryPregnancyAnomaly[2].other_description",
        // TODO(capture): validate Delivery.patient_name before enabling automatic extraction.
        "Delivery.patient_name",
        // TODO(capture): validate MotherEarlyPP.complications_present before enabling automatic extraction.
        "MotherEarlyPP.complications_present",
        // TODO(capture): validate MotherEarlyPP.medications_taken before enabling automatic extraction.
        "MotherEarlyPP.medications_taken",
        // TODO(capture): validate NeonateEarlyPN.danger_signs_other before enabling automatic extraction.
        "NeonateEarlyPN.danger_signs_other",
        // TODO(capture): validate NeonateEarlyPN.trauma_or_malformations_other before enabling automatic extraction.
        "NeonateEarlyPN.trauma_or_malformations_other",
        // TODO(capture): validate NeonateEarlyPN.advice_given before enabling automatic extraction.
        "NeonateEarlyPN.advice_given",
        // TODO(capture): validate MotherLatePP.complications_present before enabling automatic extraction.
        "MotherLatePP.complications_present",
        // TODO(capture): validate MotherLatePP.medications_taken before enabling automatic extraction.
        "MotherLatePP.medications_taken",
        // TODO(capture): validate NeonateLatePN.danger_signs_other before enabling automatic extraction.
        "NeonateLatePN.danger_signs_other",
        // TODO(capture): validate NeonateLatePN.trauma_or_malformations_other before enabling automatic extraction.
        "NeonateLatePN.trauma_or_malformations_other",
        // TODO(capture): validate NeonateLatePN.advice_given before enabling automatic extraction.
        "NeonateLatePN.advice_given",
    )
}
