package com.sanad.app.infrastructure.sync

import androidx.test.platform.app.InstrumentationRegistry
import com.sanad.app.domain.model.*
import com.sanad.app.domain.repository.*
import com.sanad.app.domain.schema.FormType
import com.sanad.app.domain.service.IRecordSyncService
import kotlinx.coroutines.flow.*
import org.junit.Assert.*
import org.junit.Test
import java.util.UUID
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong

class SyncTimestampInstrumentedTest {
    @Test fun timestampRequiresCompleteSuccessAndDoesNotAdvanceWhenIdleOrFailed() {
        val context=InstrumentationRegistry.getInstrumentation().targetContext
        val namespace="sync-clock-test-${UUID.randomUUID()}"
        val patient=Patient("p","CIN","Patient","Test")
        val patients=MemoryPatients(patient);val records=MemoryRecords();val service=ControlledSync();val clock=AtomicLong(1000)
        var coordinator=RecordSyncCoordinator(context,records,service,patients,namespace,clock::get,30)
        try {
            waitFor { service.patientCalls.get()>0 }
            assertNull(coordinator.lastSyncedAt.value)
            service.allowPatients=true
            waitFor { coordinator.lastSyncedAt.value==1000L }
            val patientCalls=service.patientCalls.get()
            clock.set(2000);Thread.sleep(150)
            assertEquals(1000L,coordinator.lastSyncedAt.value);assertEquals(patientCalls,service.patientCalls.get())
            records.rows.value=listOf(RecordWithForm(Record("r",patient.id,FormType.RecordDetails,createdAt=100),patient,mapOf("region" to "Test")))
            waitFor { service.recordCalls.get()>0 }
            assertEquals(1000L,coordinator.lastSyncedAt.value)
            clock.set(3000);service.allowRecords=true
            waitFor { coordinator.lastSyncedAt.value==3000L }
            coordinator.close()
            val count=service.recordCalls.get()
            clock.set(3500)
            coordinator=RecordSyncCoordinator(context,records,service,patients,namespace,clock::get,30)
            assertEquals(3000L,coordinator.lastSyncedAt.value)
            Thread.sleep(150);assertEquals(count,service.recordCalls.get());assertEquals(3000L,coordinator.lastSyncedAt.value)
            // A name update syncs the Patient row without re-uploading all linked photos.
            val beforeRename=service.patientCalls.get()
            service.allowPatients=false;clock.set(4000);patients.rows.value=listOf(patient.copy(firstName="Updated"))
            waitFor { service.patientCalls.get()>beforeRename }
            assertEquals(3000L,coordinator.lastSyncedAt.value)
            service.allowPatients=true
            waitFor { coordinator.lastSyncedAt.value==4000L }
            assertEquals(count,service.recordCalls.get())
        } finally { coordinator.close();context.getSharedPreferences(namespace,0).edit().clear().commit() }
    }
    private fun waitFor(check: ()->Boolean) {
        val deadline=System.currentTimeMillis()+15000
        while(!check()) { if(System.currentTimeMillis()>deadline)fail("Sync state did not settle");Thread.sleep(20) }
    }
}
private class ControlledSync:IRecordSyncService {
    @Volatile var allowPatients=false
    @Volatile var allowRecords=false
    val patientCalls=AtomicInteger();val recordCalls=AtomicInteger()
    override suspend fun syncPatients(patients:List<Patient>):Result<Int> { patientCalls.incrementAndGet();return if(allowPatients)Result.success(patients.size) else Result.failure(IllegalStateException("Offline")) }
    override suspend fun sync(records:List<RecordWithForm>):Result<Int> { recordCalls.incrementAndGet();return if(allowRecords)Result.success(records.size) else Result.failure(IllegalStateException("Offline")) }
}
private class MemoryPatients(patient:Patient):IPatientRepository {
    val rows=MutableStateFlow(listOf(patient))
    override suspend fun save(patient:Patient) { rows.value=rows.value.filterNot { it.id==patient.id }+patient }
    override suspend fun findById(id:String)=rows.value.firstOrNull { it.id==id }
    override suspend fun findByCin(cin:String)=rows.value.firstOrNull { it.cin==cin }
    override fun observeAll():Flow<List<Patient>> = rows
}
private class MemoryRecords:IRecordRepository {
    val rows=MutableStateFlow(emptyList<RecordWithForm>())
    override suspend fun save(patient:Patient,record:Record,fields:Map<String,String>) { rows.value=rows.value+RecordWithForm(record,patient,fields) }
    override suspend fun findById(id:String)=rows.value.firstOrNull { it.id==id }
    override fun observeAll():Flow<List<RecordWithForm>> = rows
    override fun search(query:String):Flow<List<RecordWithForm>> = rows
}
