package com.sanad.app.infrastructure.persistence.entity

import androidx.room.*
import com.sanad.app.domain.schema.*

// Generated from DATABASE_SCHEMA.md. Do not add unschematized columns.
@Entity(tableName = "Record",
    foreignKeys = [ForeignKey(entity = PatientEntity::class, parentColumns = ["id"], childColumns = ["patient_id"], onDelete = ForeignKey.NO_ACTION)],
    indices = [Index(value = ["patient_id"], unique = false), Index(value = ["created_at"], unique = false), Index(value = ["review_status", "created_at"], unique = false)])
data class RecordEntity(
    @PrimaryKey val id: String,
    val patient_id: String,
    val form_type: FormType,
    val created_at: Long,
    @ColumnInfo(defaultValue = "0") val review_status: Boolean = false,
    val record_images: List<String>? = null,
    @ColumnInfo(defaultValue = "'{}'") val record_data: String = "{}",
)
