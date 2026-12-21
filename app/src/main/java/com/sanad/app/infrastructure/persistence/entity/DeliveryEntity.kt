package com.sanad.app.infrastructure.persistence.entity

import androidx.room.*
import com.sanad.app.domain.schema.*

// Generated from DATABASE_SCHEMA.md. Do not add unschematized columns.
@Entity(tableName = "Delivery",
    foreignKeys = [ForeignKey(entity = RecordEntity::class, parentColumns = ["id"], childColumns = ["record_id"], onDelete = ForeignKey.NO_ACTION)],
    indices = [Index(value = ["record_id"], unique = true)])
data class DeliveryEntity(
    @PrimaryKey val id: String,
    val record_id: String,
    val patient_name: String? = null,
    val delivery_setting: DeliveryDeliverySetting? = null,
    val facility_type: DeliveryFacilityType? = null,
    val other_facility_type: String? = null,
    val qualified_attendant_present: Boolean? = null,
    val other_attendant: String? = null,
    val delivery_date: String? = null,
    val delivery_mode: DeliveryDeliveryMode? = null,
    val instruments_forceps: Boolean? = null,
    val instruments_vacuum: Boolean? = null,
    val episiotomy: Boolean? = null,
    val cesarean_indication: String? = null,
    val complications_present: Boolean? = null,
    val complication_timing_during_delivery: Boolean? = null,
    val complication_timing_postpartum: Boolean? = null,
    val complication_types_preeclampsia: Boolean? = null,
    val complication_types_eclampsia: Boolean? = null,
    val complication_types_hemorrhage: Boolean? = null,
    val complication_types_infection: Boolean? = null,
    val complication_types_other: Boolean? = null,
    val other_complication: String? = null,
    val newborn_status: DeliveryNewbornStatus? = null,
    val newborn_sex: String? = null,
    val birth_weight_g: Double? = null,
    val head_circumference_cm: Double? = null,
    val newborn_abnormality: String? = null,
    val gestational_age_weeks: Double? = null,
)
