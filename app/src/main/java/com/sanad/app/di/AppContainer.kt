package com.sanad.app.di

import android.content.Context
import androidx.room.Room
import com.sanad.app.application.services.PatientService
import com.sanad.app.application.services.PatientSessionService
import com.sanad.app.application.services.RecordService
import com.sanad.app.application.services.ScanService
import com.sanad.app.application.services.ScanWorkflowService
import com.sanad.app.domain.repository.IRecordRepository
import com.sanad.app.domain.repository.IPatientRepository
import com.sanad.app.domain.service.IFieldExtractionService
import com.sanad.app.domain.service.IFormClassificationService
import com.sanad.app.domain.service.IFormRecognitionService
import com.sanad.app.infrastructure.ocr.PlaceholderFieldExtractionService
import com.sanad.app.infrastructure.ocr.OnDeviceFormClassificationService
import com.sanad.app.infrastructure.ocr.PlaceholderFormRecognitionService
import com.sanad.app.infrastructure.ocr.OnDeviceFormProcessingService
import com.sanad.app.infrastructure.assets.AndroidFormAssetCatalog
import com.sanad.app.infrastructure.persistence.database.SanadDatabase
import com.sanad.app.infrastructure.persistence.repository.RecordRepository
import com.sanad.app.infrastructure.persistence.repository.PatientRepository

class AppContainer(context: Context) : AutoCloseable {
    private val database = Room.databaseBuilder(context, SanadDatabase::class.java, "sanad.db")
        .addMigrations(com.sanad.app.infrastructure.persistence.database.RelationalMigration(context, 1), com.sanad.app.infrastructure.persistence.database.RelationalMigration(context, 2), com.sanad.app.infrastructure.persistence.database.RecordImagesMigration(context), com.sanad.app.infrastructure.persistence.database.RecordDataMigration())
        .addCallback(object : androidx.room.RoomDatabase.Callback() {
            override fun onCreate(db: androidx.sqlite.db.SupportSQLiteDatabase) { com.sanad.app.infrastructure.persistence.database.SchemaSql.installChecks(db) }
        })
        .build()

    val formAssetCatalog = AndroidFormAssetCatalog(com.sanad.runtime.OtaAssets(context))

    val patientRepository: IPatientRepository = PatientRepository(database.schemaDao())
    val recordRepository: IRecordRepository = RecordRepository(database)

    val classificationService: IFormClassificationService = OnDeviceFormClassificationService(context.applicationContext)
    val recognitionService: IFormRecognitionService = PlaceholderFormRecognitionService()
    val extractionService: IFieldExtractionService = PlaceholderFieldExtractionService()
    val formProcessingService = OnDeviceFormProcessingService(context.applicationContext)

    val patientService = PatientService(patientRepository)
    val patientSessionService = PatientSessionService(com.sanad.app.infrastructure.persistence.AndroidPatientSessionStore(context.applicationContext))
    val recordImageStore = com.sanad.app.infrastructure.persistence.images.AndroidRecordImageStore(context.applicationContext)
    val recordService = RecordService(recordRepository, patientService, recordImageStore,
        com.sanad.app.infrastructure.persistence.AndroidRecordReviewStore(context.applicationContext))
    private val supabaseConfig = com.sanad.runtime.OtaAssets(context).file("models/supabase.json")?.readText()?.let {
        com.sanad.app.infrastructure.sync.SupabaseConfig.fromJson(it)
    } ?: com.sanad.app.infrastructure.sync.SupabaseConfig.DEFAULT
    val supabaseClient = com.sanad.app.infrastructure.sync.SupabaseClient(supabaseConfig)
    val recordSyncService = com.sanad.app.infrastructure.sync.SupabaseRecordSyncService(supabaseClient, recordImageStore::resolve)
    private val recordSyncCoordinator = com.sanad.app.infrastructure.sync.RecordSyncCoordinator(context.applicationContext, recordRepository, recordSyncService, patientRepository)
    val lastSyncedAt get() = recordSyncCoordinator.lastSyncedAt
    val scanService = ScanService(classificationService, recognitionService, extractionService, formProcessingService)
    val scanWorkflowService = ScanWorkflowService(scanService,patientSessionService)
    override fun close() { recordSyncCoordinator.close(); formProcessingService.close(); database.close() }
    suspend fun shutdown() {
        recordSyncCoordinator.closeAndJoin()
        kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
            formProcessingService.close(); database.close()
        }
    }
}
