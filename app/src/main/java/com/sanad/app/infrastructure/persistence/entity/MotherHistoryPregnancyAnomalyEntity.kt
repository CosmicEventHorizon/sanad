package com.sanad.app.infrastructure.persistence.entity

import androidx.room.*
import com.sanad.app.domain.schema.*

// Generated from DATABASE_SCHEMA.md. Do not add unschematized columns.
@Entity(tableName = "MotherHistoryPregnancyAnomaly",
    foreignKeys = [ForeignKey(entity = RecordEntity::class, parentColumns = ["id"], childColumns = ["record_id"], onDelete = ForeignKey.NO_ACTION), ForeignKey(entity = MotherHistoryEntity::class, parentColumns = ["record_id"], childColumns = ["record_id"], onDelete = ForeignKey.NO_ACTION)],
    indices = [Index(value = ["record_id", "anomaly_type"], unique = true)])
data class MotherHistoryPregnancyAnomalyEntity(
    @PrimaryKey val id: String,
    val record_id: String,
    val anomaly_type: MotherHistoryPregnancyAnomalyAnomalyType,
    val count: Long? = null,
    val date: String? = null,
    val place: String? = null,
    val gestational_age_weeks: Double? = null,
    val other_description: String? = null,
)
