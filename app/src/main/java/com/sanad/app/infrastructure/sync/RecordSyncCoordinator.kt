package com.sanad.app.infrastructure.sync

import android.content.Context
import com.sanad.app.domain.repository.IRecordRepository
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.collectLatest
import java.security.MessageDigest

/** Retry unsent local records while the feature is open, and again at next launch.
 * TODO(sync-background): a host-owned scheduler is required for closed-app retries.
 * TODO(sync-pull): server-to-device download/conflict resolution is not implemented yet.
 */
class RecordSyncCoordinator(context: Context, repository: IRecordRepository, service: SupabaseRecordSyncService): AutoCloseable {
    private val scope=CoroutineScope(SupervisorJob()+Dispatchers.IO)
    private val prefs=context.getSharedPreferences("supabase_synced_records",Context.MODE_PRIVATE)
    private val mutableError=MutableStateFlow<String?>(null)
    val lastError=mutableError.asStateFlow()
    init {
        scope.launch {
            repository.observeAll().collectLatest { records ->
                while(currentCoroutineContext().isActive) {
                    var failure: String?=null
                    for(record in records) {
                        ensureActive()
                        val fingerprint=MessageDigest.getInstance("SHA-256").digest(record.copy(fields=record.fields.toSortedMap()).toString().toByteArray()).joinToString("") { "%02x".format(it) }
                        if(prefs.getString(record.id,null)==fingerprint)continue
                        val result=service.sync(listOf(record))
                        if(result.isSuccess)prefs.edit().putString(record.id,fingerprint).apply()
                        else { failure=result.exceptionOrNull()?.message ?: "Supabase synchronization failed" }
                    }
                    mutableError.value=failure
                    delay(60000)
                }
            }
        }
    }
    override fun close() { scope.cancel() }
}
