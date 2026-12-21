package com.sanad.app.infrastructure.persistence.database

import androidx.room.*
import com.sanad.app.infrastructure.persistence.entity.*
import com.sanad.app.infrastructure.persistence.dao.SchemaDao

@Database(entities = [PatientEntity::class, RecordEntity::class, RecordDetailsEntity::class, MotherHistoryEntity::class, MotherHistoryPregnancyAnomalyEntity::class, MotherHistoryDeliveryEntity::class, PregnancyEntity::class, PregnancyVisitEntity::class, DeliveryEntity::class, MotherEarlyPPEntity::class, NeonateEarlyPNEntity::class, MotherLatePPEntity::class, NeonateLatePNEntity::class], version = 4, exportSchema = true)
@TypeConverters(RecordImagesConverter::class)
abstract class SanadDatabase : RoomDatabase() {
    abstract fun schemaDao(): SchemaDao
}
