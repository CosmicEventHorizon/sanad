package com.sanad.app.infrastructure.persistence.repository
import androidx.room.withTransaction
import com.sanad.app.domain.model.*
import com.sanad.app.domain.repository.*
import com.sanad.app.infrastructure.persistence.dao.SchemaDao
import com.sanad.app.infrastructure.persistence.database.SanadDatabase
import com.sanad.app.infrastructure.persistence.entity.*
import kotlinx.coroutines.flow.map
class PatientRepository(private val dao: SchemaDao): IPatientRepository {
    override suspend fun save(patient: Patient) = dao.putPatient(patient.entity())
    override suspend fun findById(id: String) = dao.getPatient(id)?.domain()
    override suspend fun findByCin(cin: String) = dao.patientByCin(cin)?.domain()
    override fun observeAll() = dao.patients().map { rows -> rows.map { it.domain() } }
}
class RecordRepository(private val database: SanadDatabase): IRecordRepository {
    private val dao get() = database.schemaDao()
    override suspend fun save(patient: Patient,record: Record,fields: Map<String,String>) = database.withTransaction {
        require(patient.id==record.patientId && patient.cin.isNotBlank())
        require(fields.keys.all { it in com.sanad.app.domain.schema.SchemaFields.types.getValue(record.formType.name) }) { "Unknown form field" }
        val prior=dao.getRecord(record.id)
        require(prior==null || prior.form_type==record.formType) { "A Record's form type cannot change" }
        dao.putPatient(patient.entity())
        // Raw recognition is a first-write snapshot, independent of later edits/review.
        dao.putRecord(RecordEntity(record.id,record.patientId,record.formType,record.createdAt,record.reviewStatus,record.recordImages,prior?.record_data ?: record.recordData))
        FormRows.write(dao,record.formType,record.id,fields)
        // Record and its concrete subtype commit atomically, or both roll back.
    }
    override suspend fun findById(id: String): RecordWithForm? = database.withTransaction {
        dao.getRecord(id)?.let { row -> RecordWithForm(Record(row.id,row.patient_id,row.form_type,row.created_at,row.review_status,row.record_images,row.record_data),checkNotNull(dao.getPatient(row.patient_id)).domain(),FormRows.read(dao,row.form_type,row.id)) }
    }
    override fun observeAll() = dao.records().map { rows -> rows.mapNotNull { findById(it.id) } }
    override fun search(query: String) = observeAll().map { rows -> rows.filter { record -> listOf(record.patient.cin,record.patientName,record.patientId,record.visitDate,record.formType).any { it.contains(query,ignoreCase=true) } } }
}
private fun Patient.entity() = PatientEntity(id,cin,firstName,lastName,dateOfBirth)
private fun PatientEntity.domain() = Patient(id,cin,first_name,last_name,date_of_birth)
