package com.sanad.app.infrastructure.persistence.entity

import androidx.room.*
import com.sanad.app.domain.schema.*

// Generated from DATABASE_SCHEMA.md. Do not add unschematized columns.
@Entity(tableName = "Patient")
data class PatientEntity(
    @PrimaryKey val id: String,
    val cin: String,
    val first_name: String? = null,
    val last_name: String? = null,
    val date_of_birth: String? = null,
)
