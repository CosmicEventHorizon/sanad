package com.sanad.app.infrastructure.persistence.dao

import androidx.room.*
import kotlinx.coroutines.flow.Flow
import com.sanad.app.infrastructure.persistence.entity.*

@Dao
interface SchemaDao {
    @Upsert suspend fun putPatient(row: PatientEntity)
    @Query("SELECT * FROM `Patient` WHERE id = :id") suspend fun getPatient(id: String): PatientEntity?
    @Upsert suspend fun putRecord(row: RecordEntity)
    @Query("SELECT * FROM `Record` WHERE id = :id") suspend fun getRecord(id: String): RecordEntity?
    @Upsert suspend fun putRecordDetails(row: RecordDetailsEntity)
    @Query("SELECT * FROM `RecordDetails` WHERE record_id = :id") suspend fun getRecordDetails(id: String): RecordDetailsEntity?
    @Query("DELETE FROM `RecordDetails` WHERE record_id = :id") suspend fun deleteRecordDetails(id: String)
    @Upsert suspend fun putMotherHistory(row: MotherHistoryEntity)
    @Query("SELECT * FROM `MotherHistory` WHERE record_id = :id") suspend fun getMotherHistory(id: String): MotherHistoryEntity?
    @Query("DELETE FROM `MotherHistory` WHERE record_id = :id") suspend fun deleteMotherHistory(id: String)
    @Upsert suspend fun putMotherHistoryPregnancyAnomaly(row: MotherHistoryPregnancyAnomalyEntity)
    @Query("SELECT * FROM `MotherHistoryPregnancyAnomaly` WHERE record_id = :id") suspend fun getMotherHistoryPregnancyAnomaly(id: String): List<MotherHistoryPregnancyAnomalyEntity>
    @Query("DELETE FROM `MotherHistoryPregnancyAnomaly` WHERE record_id = :id") suspend fun deleteMotherHistoryPregnancyAnomaly(id: String)
    @Upsert suspend fun putMotherHistoryDelivery(row: MotherHistoryDeliveryEntity)
    @Query("SELECT * FROM `MotherHistoryDelivery` WHERE record_id = :id") suspend fun getMotherHistoryDelivery(id: String): List<MotherHistoryDeliveryEntity>
    @Query("DELETE FROM `MotherHistoryDelivery` WHERE record_id = :id") suspend fun deleteMotherHistoryDelivery(id: String)
    @Upsert suspend fun putPregnancy(row: PregnancyEntity)
    @Query("SELECT * FROM `Pregnancy` WHERE record_id = :id") suspend fun getPregnancy(id: String): PregnancyEntity?
    @Query("DELETE FROM `Pregnancy` WHERE record_id = :id") suspend fun deletePregnancy(id: String)
    @Upsert suspend fun putPregnancyVisit(row: PregnancyVisitEntity)
    @Query("SELECT * FROM `PregnancyVisit` WHERE record_id = :id") suspend fun getPregnancyVisit(id: String): List<PregnancyVisitEntity>
    @Query("DELETE FROM `PregnancyVisit` WHERE record_id = :id") suspend fun deletePregnancyVisit(id: String)
    @Upsert suspend fun putDelivery(row: DeliveryEntity)
    @Query("SELECT * FROM `Delivery` WHERE record_id = :id") suspend fun getDelivery(id: String): DeliveryEntity?
    @Query("DELETE FROM `Delivery` WHERE record_id = :id") suspend fun deleteDelivery(id: String)
    @Upsert suspend fun putMotherEarlyPP(row: MotherEarlyPPEntity)
    @Query("SELECT * FROM `MotherEarlyPP` WHERE record_id = :id") suspend fun getMotherEarlyPP(id: String): MotherEarlyPPEntity?
    @Query("DELETE FROM `MotherEarlyPP` WHERE record_id = :id") suspend fun deleteMotherEarlyPP(id: String)
    @Upsert suspend fun putNeonateEarlyPN(row: NeonateEarlyPNEntity)
    @Query("SELECT * FROM `NeonateEarlyPN` WHERE record_id = :id") suspend fun getNeonateEarlyPN(id: String): NeonateEarlyPNEntity?
    @Query("DELETE FROM `NeonateEarlyPN` WHERE record_id = :id") suspend fun deleteNeonateEarlyPN(id: String)
    @Upsert suspend fun putMotherLatePP(row: MotherLatePPEntity)
    @Query("SELECT * FROM `MotherLatePP` WHERE record_id = :id") suspend fun getMotherLatePP(id: String): MotherLatePPEntity?
    @Query("DELETE FROM `MotherLatePP` WHERE record_id = :id") suspend fun deleteMotherLatePP(id: String)
    @Upsert suspend fun putNeonateLatePN(row: NeonateLatePNEntity)
    @Query("SELECT * FROM `NeonateLatePN` WHERE record_id = :id") suspend fun getNeonateLatePN(id: String): NeonateLatePNEntity?
    @Query("DELETE FROM `NeonateLatePN` WHERE record_id = :id") suspend fun deleteNeonateLatePN(id: String)
    @Query("SELECT * FROM Patient WHERE cin = :cin LIMIT 1") suspend fun patientByCin(cin: String): PatientEntity?
    @Query("SELECT * FROM Patient ORDER BY last_name, first_name") fun patients(): Flow<List<PatientEntity>>
    @Query("SELECT * FROM `Record` ORDER BY created_at DESC") fun records(): Flow<List<RecordEntity>>
    @Query("DELETE FROM `Record` WHERE id = :id") suspend fun deleteRecord(id: String)
}
