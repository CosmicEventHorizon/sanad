package com.sanad.app.infrastructure.persistence.entity

import androidx.room.*
import com.sanad.app.domain.schema.*

// Generated from DATABASE_SCHEMA.md. Do not add unschematized columns.
@Entity(tableName = "MotherHistoryDelivery",
    foreignKeys = [ForeignKey(entity = RecordEntity::class, parentColumns = ["id"], childColumns = ["record_id"], onDelete = ForeignKey.NO_ACTION), ForeignKey(entity = MotherHistoryEntity::class, parentColumns = ["record_id"], childColumns = ["record_id"], onDelete = ForeignKey.NO_ACTION)],
    indices = [Index(value = ["record_id", "delivery_number"], unique = true)])
data class MotherHistoryDeliveryEntity(
    @PrimaryKey val id: String,
    val record_id: String,
    val delivery_number: Long,
    val date: String? = null,
    val delivery_method: String? = null,
    val cesarean_indication: String? = null,
    val maternal_complication: String? = null,
    val newborn_weight_g: Double? = null,
    val newborn_complication: String? = null,
)
