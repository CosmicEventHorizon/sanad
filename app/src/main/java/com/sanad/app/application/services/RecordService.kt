package com.sanad.app.application.services
import com.sanad.app.application.dto.RecordDraft
import com.sanad.app.domain.model.Patient
import com.sanad.app.domain.model.Record
import com.sanad.app.domain.repository.IRecordRepository
import com.sanad.app.domain.schema.FormType
import com.sanad.app.infrastructure.persistence.repository.FieldValues
import java.util.UUID
import com.sanad.app.domain.service.IRecordImageStore
import com.sanad.app.domain.service.UnavailableRecordImageStore
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.withContext
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import com.sanad.app.domain.service.IRecordReviewStore
import com.sanad.app.domain.service.MemoryRecordReviewStore
import com.sanad.app.domain.service.RecordReview
class RecordService(private val repository: IRecordRepository,private val patientService: PatientService, private val images: IRecordImageStore = UnavailableRecordImageStore,
    private val reviews:IRecordReviewStore = MemoryRecordReviewStore()) {
    private val reviewChanges=MutableStateFlow(0L)
    private val reviewMutex=Mutex()
    private suspend fun withReview(item:com.sanad.app.domain.model.RecordWithForm):com.sanad.app.domain.model.RecordWithForm = reviewMutex.withLock {
        val review=reviews.read(item.id) ?: return@withLock item
        val record=item.record.copy(reviewStatus=review.reviewed)
        // Recover a process interruption between the atomic metadata write and
        // the Room update, so seen progress also reaches remote review_status.
        if(record.reviewStatus!=item.reviewStatus)repository.save(item.patient,record,item.fields)
        item.copy(record=record,review=review)
    }
    fun observeRecords(query: String = "") = combine(if(query.isBlank()) repository.observeAll() else repository.search(query.trim()),reviewChanges) { rows,_->rows.map { withReview(it) } }
    suspend fun get(id: String) = repository.findById(id)?.let { withReview(it) }
    suspend fun markFieldSeen(id:String,key:String) = reviewMutex.withLock {
        val item=repository.findById(id) ?: return@withLock null
        val prior=reviews.read(id) ?: com.sanad.app.infrastructure.ocr.FormFieldValidation.issues(item.formType,item.fields).keys.let { required->
            RecordReview(requiredKeys=required,seenKeys=if(item.reviewStatus)required else emptySet())
        }
        if(key !in prior.requiredKeys)return@withLock item.copy(review=prior)
        val next=prior.copy(seenKeys=prior.seenKeys+key)
        if(next==prior && item.reviewStatus==next.reviewed)return@withLock item.copy(review=next)
        withContext(NonCancellable) {
            reviews.write(id,next)
            try {
                if(item.reviewStatus!=next.reviewed)repository.save(item.patient,item.record.copy(reviewStatus=next.reviewed),item.fields)
            } catch(error:Exception) { reviews.write(id,prior);throw error }
        }
        reviewChanges.value++
        item.copy(record=item.record.copy(reviewStatus=next.reviewed),review=next)
    }
    /** Saving does not certify unseen warnings or require correcting OCR first. */
    suspend fun saveVerified(draft: RecordDraft): String {
        val cin=draft.cin.trim();require(cin.isNotBlank()) { "CIN is required" }
        val type=FormType.valueOf(draft.formType)
        val existing=if(draft.selectedPatientId!=null)checkNotNull(patientService.get(draft.selectedPatientId)).also {
            require(it.cin==cin) { "Selected patient and CIN must match" }
        } else patientService.findByCin(cin)
        val dob=FieldValues(mapOf("date_of_birth" to com.sanad.app.infrastructure.ocr.PostReadParser.normalize("Patient","date_of_birth",draft.dateOfBirth))).date("date_of_birth")
        val patient=Patient(existing?.id ?: UUID.randomUUID().toString(),cin,com.sanad.app.infrastructure.ocr.PostReadParser.name(draft.firstName).ifBlank { null } ?: existing?.firstName,com.sanad.app.infrastructure.ocr.PostReadParser.name(draft.lastName).ifBlank { null } ?: existing?.lastName,dob ?: existing?.dateOfBirth)
        val fields=draft.formFields.mapValues { (key,value)->com.sanad.app.infrastructure.ocr.PostReadParser.normalize(draft.formType,key,value) }.toMutableMap()
        val required=com.sanad.app.infrastructure.ocr.FormFieldValidation.issues(draft.formType,fields).keys.toMutableSet()
        val raw=mutableMapOf<String,String>()
        // SQL columns remain typed. Preserve unrepresentable readings in local
        // review metadata and save null in their column; never fabricate a year.
        val types=com.sanad.app.domain.schema.SchemaFields.types.getValue(draft.formType)
        for((key,value) in fields.toMap()) {
            if(value.isBlank() || types[key] !in setOf("INTEGER","REAL","DATE","BOOLEAN","ENUM"))continue
            val checked=com.sanad.app.infrastructure.ocr.FormFieldValidation.check(draft.formType,key,value)
            val fits=runCatching {
                require(!checked.malformed)
                val v=FieldValues(mapOf(key to checked.value))
                when(types[key]) {
                    "DATE" -> { require(com.sanad.app.infrastructure.ocr.PostReadParser.date(value).problems().isEmpty());v.date(key) }
                    "INTEGER" -> v.integer(key)
                    "REAL" -> v.decimal(key)
                    "BOOLEAN" -> v.boolean(key)
                    else -> Unit
                }
            }.isSuccess
            if(fits)fields[key]=checked.value else { raw[key]=value;fields[key]="";required+=key }
        }
        if(type==FormType.MotherHistory) {
            require(fields["cin"].isNullOrBlank() || com.sanad.app.infrastructure.ocr.PostReadParser.identifier(fields.getValue("cin"))==com.sanad.app.infrastructure.ocr.PostReadParser.identifier(cin)) { "Patient CIN and MotherHistory CIN must match" };fields["cin"]=cin
        }
        val id=UUID.randomUUID().toString()
        val savedImages=images.save(id,(listOfNotNull(draft.sourceImageUri)+draft.additionalImageUris).distinct())
        val review=RecordReview(raw,required,draft.seenFieldKeys.intersect(required))
        try {
            reviews.write(id,review)
            repository.save(patient,Record(id,patient.id,type,reviewStatus=review.reviewed,recordImages=savedImages,recordData=draft.recordData),fields)
        } catch (failure: Exception) {
            withContext(NonCancellable) {
                // A cancellation after commit must not remove an image already referenced by Room.
                if (runCatching { repository.findById(id) == null }.getOrDefault(false)) {
                    images.remove(savedImages);reviews.remove(id)
                }
            }
            throw failure
        }
        return id
    }
}
