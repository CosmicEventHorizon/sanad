package com.sanad.app.infrastructure.persistence.entity

import androidx.room.*
import com.sanad.app.domain.schema.*

// Generated from DATABASE_SCHEMA.md. Do not add unschematized columns.
@Entity(tableName = "RecordDetails",
    foreignKeys = [ForeignKey(entity = RecordEntity::class, parentColumns = ["id"], childColumns = ["record_id"], onDelete = ForeignKey.NO_ACTION)],
    indices = [Index(value = ["record_id"], unique = true)])
data class RecordDetailsEntity(
    @PrimaryKey val id: String,
    val record_id: String,
    val form_number: String? = null,
    val region: String? = null,
    val province: String? = null,
    val health_facility_name: String? = null,
    val health_facility_type: RecordDetailsHealthFacilityType? = null,
    val facility_mobility: RecordDetailsFacilityMobility? = null,
    val parturient_name: String? = null,
    val high_risk_pregnancy: Boolean? = null,
    val risk_factors_anemia: Boolean? = null,
    val risk_factors_metrorrhagia: Boolean? = null,
    val risk_factors_hypertension: Boolean? = null,
    val risk_factors_infection: Boolean? = null,
    val risk_factors_diabetes: Boolean? = null,
    val risk_factors_preeclampsia: Boolean? = null,
    val risk_factors_cardiopathy: Boolean? = null,
    val risk_factors_eclampsia: Boolean? = null,
    val risk_factors_other: String? = null,
)
