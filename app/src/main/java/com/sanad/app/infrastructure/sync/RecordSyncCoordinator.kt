package com.sanad.app.infrastructure.sync

import android.content.Context
import com.sanad.app.domain.repository.IRecordRepository
import com.sanad.app.domain.repository.IPatientRepository
import com.sanad.app.domain.service.IRecordSyncService
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.*
import java.security.MessageDigest

/** Upload-only retries while open. A timestamp means the whole observed dataset synced.
 * TODO(sync-background): add host-owned closed-app retries.
 * TODO(sync-pull): server-to-device download/conflict resolution remains unimplemented.
 */
class RecordSyncCoordinator(
    context: Context, repository: IRecordRepository, service: IRecordSyncService,
    patients: IPatientRepository,
    preferenceName: String = "supabase_synced_records",
    private val clock: ()->Long = System::currentTimeMillis,
    retryMillis: Long = 60000,
): AutoCloseable {
    private val scope=CoroutineScope(SupervisorJob()+Dispatchers.IO)
    private val prefs=context.getSharedPreferences(preferenceName,Context.MODE_PRIVATE)
    private val mutableError=MutableStateFlow<String?>(null)
    val lastError=mutableError.asStateFlow()
    private val mutableTime=MutableStateFlow(prefs.getLong("last_successful_sync_at",0).takeIf { it>0 })
    val lastSyncedAt=mutableTime.asStateFlow()
    init {
        scope.launch {
            combine(repository.observeAll(),patients.observeAll()) { records,rows -> records to rows }.collectLatest { (records,patientRows) ->
                val byId=patientRows.associateBy { it.id }
                while(currentCoroutineContext().isActive) {
                    var failure: String?=null
                    var uploaded=false
                    val failedPatients=mutableSetOf<String>()
                    for(patient in patientRows) {
                        ensureActive()
                        val key="patient:${patient.id}";val hash=fingerprint(patient.toString())
                        if(prefs.getString(key,null)==hash)continue
                        val result=service.syncPatients(listOf(patient))
                        if(result.isSuccess) { prefs.edit().putString(key,hash).apply();uploaded=true }
                        else { failedPatients+=patient.id;failure=result.exceptionOrNull()?.message ?: "Patient synchronization failed" }
                    }
                    for(source in records) {
                        ensureActive()
                        val record=byId[source.patientId]?.let { source.copy(patient=it) } ?: source
                        val legacy=fingerprint(record.copy(fields=record.fields.toSortedMap()).toString())
                        // Patient updates sync separately: they must not re-upload every photo.
                        val hash=fingerprint(record.record.toString()+"\n"+record.fields.toSortedMap().toString())
                        val key="record-v2:${record.id}"
                        val complete=prefs.getString(key,null)==hash || (prefs.getString(key,null)==null && prefs.getString(record.id,null)==legacy)
                        if(complete) {
                            val editor=prefs.edit().putString(key,hash)
                            // Preserve retry behavior if an older feature is restored after a failed patient upload.
                            if(record.patientId !in failedPatients)editor.putString(record.id,legacy)
                            editor.apply();continue
                        }
                        val result=service.sync(listOf(record))
                        if(result.isSuccess) { prefs.edit().putString(key,hash).putString(record.id,legacy).apply();uploaded=true }
                        else failure=result.exceptionOrNull()?.message ?: "Record synchronization failed"
                    }
                    ensureActive()
                    mutableError.value=failure
                    if(uploaded && failure==null) {
                        val now=clock();prefs.edit().putLong("last_successful_sync_at",now).apply();mutableTime.value=now
                    }
                    delay(retryMillis)
                }
            }
        }
    }
    private fun fingerprint(value: String) = MessageDigest.getInstance("SHA-256").digest(value.toByteArray()).joinToString("") { "%02x".format(it) }
    override fun close() { scope.cancel() }
    suspend fun closeAndJoin() { checkNotNull(scope.coroutineContext[Job]).cancelAndJoin() }
}
