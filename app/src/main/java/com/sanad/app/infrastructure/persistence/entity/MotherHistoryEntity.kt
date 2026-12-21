package com.sanad.app.infrastructure.persistence.entity

import androidx.room.*
import com.sanad.app.domain.schema.*

// Generated from DATABASE_SCHEMA.md. Do not add unschematized columns.
@Entity(tableName = "MotherHistory",
    foreignKeys = [ForeignKey(entity = RecordEntity::class, parentColumns = ["id"], childColumns = ["record_id"], onDelete = ForeignKey.NO_ACTION)],
    indices = [Index(value = ["record_id"], unique = true)])
data class MotherHistoryEntity(
    @PrimaryKey val id: String,
    val record_id: String,
    val age_years: Long? = null,
    val cin: String,
    val education_level: String? = null,
    val occupation: String? = null,
    val address: String? = null,
    val phone: String? = null,
    val spouse_name: String? = null,
    val spouse_occupation: String? = null,
    val consanguinity: Boolean? = null,
    val desired_pregnancy: Boolean? = null,
    val family_history_woman_family_hypertension: String? = null,
    val family_history_spouse_family_hypertension: String? = null,
    val family_history_woman_family_diabetes: String? = null,
    val family_history_spouse_family_diabetes: String? = null,
    val family_history_woman_family_hereditary_diseases: String? = null,
    val family_history_spouse_family_hereditary_diseases: String? = null,
    val family_history_woman_family_malformations: String? = null,
    val family_history_spouse_family_malformations: String? = null,
    val family_history_woman_family_allergies: String? = null,
    val family_history_spouse_family_allergies: String? = null,
    val woman_history_medical: String? = null,
    val woman_history_surgical: String? = null,
    val woman_history_gynecological: String? = null,
    val gravidity: Long? = null,
    val parity: Long? = null,
    val living_children: Long? = null,
    val tetanus_vaccination_dose_1: Boolean? = null,
    val tetanus_vaccination_dose_2: Boolean? = null,
    val tetanus_vaccination_dose_3: Boolean? = null,
    val tetanus_vaccination_dose_4: Boolean? = null,
    val tetanus_vaccination_dose_5: Boolean? = null,
    val rubella_vaccinated: Boolean? = null,
    val rubella_vaccination_date: String? = null,
    val hepatitis_b_vaccinated: Boolean? = null,
    val hepatitis_b_vaccination_date: String? = null,
    val cervical_smear_or_via_result: String? = null,
)
