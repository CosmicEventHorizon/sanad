package com.sanad.app.domain.repository
import com.sanad.app.domain.model.*
import kotlinx.coroutines.flow.Flow
interface IRecordRepository {
    suspend fun save(patient: Patient, record: Record, fields: Map<String,String>)
    suspend fun findById(id: String): RecordWithForm?
    fun observeAll(): Flow<List<RecordWithForm>>
    fun search(query: String): Flow<List<RecordWithForm>>
}
