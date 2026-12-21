package com.sanad.app.infrastructure.persistence.entity

import androidx.room.*
import com.sanad.app.domain.schema.*

// Generated from DATABASE_SCHEMA.md. Do not add unschematized columns.
@Entity(tableName = "Pregnancy",
    foreignKeys = [ForeignKey(entity = RecordEntity::class, parentColumns = ["id"], childColumns = ["record_id"], onDelete = ForeignKey.NO_ACTION)],
    indices = [Index(value = ["record_id"], unique = true)])
data class PregnancyEntity(
    @PrimaryKey val id: String,
    val record_id: String,
    val last_menstrual_period_date: String? = null,
    val height_cm: Double? = null,
    val blood_group: PregnancyBloodGroup? = null,
    val rhesus_factor: PregnancyRhesusFactor? = null,
    val expected_delivery_date: String? = null,
    val post_term_date: String? = null,
)
