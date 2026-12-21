package com.sanad.app.infrastructure.persistence.entity

import androidx.room.*
import com.sanad.app.domain.schema.*

// Generated from DATABASE_SCHEMA.md. Do not add unschematized columns.
@Entity(tableName = "PregnancyVisit",
    foreignKeys = [ForeignKey(entity = RecordEntity::class, parentColumns = ["id"], childColumns = ["record_id"], onDelete = ForeignKey.NO_ACTION), ForeignKey(entity = PregnancyEntity::class, parentColumns = ["record_id"], childColumns = ["record_id"], onDelete = ForeignKey.NO_ACTION)],
    indices = [Index(value = ["record_id", "visit_number"], unique = true)])
data class PregnancyVisitEntity(
    @PrimaryKey val id: String,
    val record_id: String,
    val visit_number: Long,
    val appointment_date: String? = null,
    val attendance_date: String? = null,
    val outreach_visits: String? = null,
    val gestational_age_weeks: Double? = null,
    val weight_kg: Double? = null,
    val systolic_bp_mmhg: Long? = null,
    val diastolic_bp_mmhg: Long? = null,
    val skeletal_abnormalities: String? = null,
    val conjunctiva_condition: String? = null,
    val breast_exam: String? = null,
    val edema: String? = null,
    val active_fetal_movements: String? = null,
    val fundal_height_cm: Double? = null,
    val fetal_heart_rate_bpm: Long? = null,
    val speculum_exam: String? = null,
    val cervix_condition: String? = null,
    val fetal_presentation: String? = null,
    val pelvis_exam: String? = null,
    val glycosuria: String? = null,
    val albuminuria: String? = null,
    val rubella_result: String? = null,
    val toxoplasmosis_result: String? = null,
    val syphilis_result: String? = null,
    val hepatitis_b_surface_antigen_result: String? = null,
    val hiv_result: String? = null,
    val hemoglobin_g_dl: Double? = null,
    val platelets_per_ul: Long? = null,
    val blood_glucose_g_l: Double? = null,
    val irregular_antibody_screen_result: String? = null,
    val iron_given: String? = null,
    val examiner_role: String? = null,
)
