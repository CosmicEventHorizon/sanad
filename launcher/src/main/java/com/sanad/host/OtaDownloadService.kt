package com.sanad.host

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.os.SystemClock
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import com.sanad.runtime.OtaCoordinator
import com.sanad.runtime.OtaManifest
import com.sanad.runtime.OtaStore
import com.sanad.runtime.OtaUpdater
import com.sanad.runtime.UpdateProgress
import java.io.File
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.sync.withLock

sealed interface DownloadState {
    data object Idle : DownloadState
    data class Running(val progress: UpdateProgress, val waiting: Boolean = false) : DownloadState
    data class Paused(val progress: UpdateProgress, val reason: String = "Download paused") : DownloadState
    data class Downloaded(val manifest: OtaManifest, val checkedAt: Long) : DownloadState
}

object OtaDownloads {
    internal val mutable = MutableStateFlow<DownloadState>(DownloadState.Idle)
    val state = mutable.asStateFlow()
    @Volatile var uiVisible = false
}

/** Owns transfers independently of Activity lifetime. Partial objects survive process death. */
class OtaDownloadService : Service() {
    companion object {
        const val NOTIFICATION_ID = 1200
        private const val CHANNEL = "sanad_updates"
        private const val PAUSE = "com.sanad.host.PAUSE_UPDATE"
        private const val RESUME = "com.sanad.host.RESUME_UPDATE"
        private const val RETRY = "com.sanad.host.RETRY_UPDATE"
        internal val productionPreparer: suspend (OtaStore, (UpdateProgress) -> Unit) -> OtaManifest = { store, callback ->
            runInterruptible(Dispatchers.IO) { OtaUpdater(store).prepareDetailed(callback) }
        }
        // Internal injection point for lifecycle tests; not exposed outside the app.
        @Volatile internal var preparer = productionPreparer
        fun start(context: Context, retry: Boolean = false) {
            ContextCompat.startForegroundService(context, Intent(context, OtaDownloadService::class.java).apply {
                if (retry) action = RETRY
            })
        }
        fun pause(context: Context) { context.startService(Intent(context, OtaDownloadService::class.java).setAction(PAUSE)) }
        fun resume(context: Context) { ContextCompat.startForegroundService(context, Intent(context, OtaDownloadService::class.java).setAction(RESUME)) }
    }
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var work: Job? = null
    @Volatile private var generation = 0
    @Volatile private var lastProgress = UpdateProgress("Checking for updates…")
    private val store by lazy { OtaStore(File(filesDir, "ota")) }
    private val preferences by lazy { getSharedPreferences("ota_download", MODE_PRIVATE) }
    private val manager by lazy { getSystemService(NotificationManager::class.java) }

    override fun onCreate() {
        super.onCreate()
        manager.createNotificationChannel(NotificationChannel(CHANNEL, "Sanad updates", NotificationManager.IMPORTANCE_LOW).apply {
            description = "Download progress for required app files and models"
            setShowBadge(false)
        })
    }
    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == PAUSE) {
            pauseDownload("Download paused")
            return START_NOT_STICKY
        }
        // Start foreground immediately, including after a system restart.
        ServiceCompat.startForeground(this, NOTIFICATION_ID, notification(lastProgress),
            if (Build.VERSION.SDK_INT >= 29) ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC else 0)
        if (intent?.action in setOf(RESUME, RETRY)) preferences.edit().putBoolean("paused", false).apply()
        if (preferences.getBoolean("paused", false)) {
            pauseDownload("Download paused")
            return START_NOT_STICKY
        }
        if (work?.isActive == true && intent?.action != RETRY) return START_STICKY
        work?.cancel()
        val run = ++generation
        work = scope.launch {
            var failures = 0
            while (isActive) {
                try {
                    update(lastProgress.copy(message = if (failures == 0) "Checking for updates…" else "Resuming download…"), run)
                    var lastPosted = 0L
                    val manifest = OtaCoordinator.mutex.withLock {
                        withDownloadWakeLock { preparer(store) { progress ->
                            val now = SystemClock.elapsedRealtime()
                            if (now - lastPosted >= 200 || progress.fraction == 1f || progress.indeterminate) {
                                lastPosted = now
                                update(progress, run)
                            }
                        } }
                    }
                    ensureActive()
                    if (generation != run) return@launch
                    OtaDownloads.mutable.value = DownloadState.Downloaded(manifest, SystemClock.elapsedRealtime())
                    finishNotification()
                    stopSelf()
                    return@launch
                } catch (cancelled: CancellationException) { throw cancelled }
                catch (failure: Exception) {
                    Log.w("SanadUpdate", "Update will resume automatically", failure)
                    if (generation != run) return@launch
                    val progress = lastProgress.copy(message = "Waiting to retry. Your downloaded files are saved.")
                    OtaDownloads.mutable.value = DownloadState.Running(progress, waiting = true)
                    manager.notify(NOTIFICATION_ID, notification(progress))
                    failures++
                    delay(minOf(60000L, failures * 5000L))
                }
            }
        }
        return START_STICKY
    }
    private suspend fun <T> withDownloadWakeLock(block: suspend () -> T): T = coroutineScope {
        val lock = getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "Sanad:ota-download").apply {
            setReferenceCounted(false)
            acquire(10 * 60 * 1000L)
        }
        val renewal = launch {
            while (isActive) { delay(8 * 60 * 1000L); lock.acquire(10 * 60 * 1000L) }
        }
        try { block() } finally { renewal.cancel(); if (lock.isHeld) lock.release() }
    }
    private fun update(progress: UpdateProgress, run: Int) {
        if (generation != run) return
        lastProgress = progress
        OtaDownloads.mutable.value = DownloadState.Running(progress)
        manager.notify(NOTIFICATION_ID, notification(progress))
    }
    private fun pauseDownload(reason: String, openAppToResume: Boolean = false) {
        generation++
        preferences.edit().putBoolean("paused", true).apply()
        work?.cancel()
        OtaDownloads.mutable.value = DownloadState.Paused(lastProgress, reason)
        stopForeground(STOP_FOREGROUND_DETACH)
        manager.notify(NOTIFICATION_ID, notification(lastProgress.copy(message = reason), paused = true, openAppToResume = openAppToResume))
        stopSelf()
    }
    override fun onTimeout(startId: Int, fgsType: Int) {
        // Android 15+ limits dataSync services to six background hours per day.
        pauseDownload("Android paused this long download. Open Sanad to resume.", openAppToResume = true)
    }
    private fun openApp() = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    private fun notification(progress: UpdateProgress, paused: Boolean = false, openAppToResume: Boolean = false): Notification {
        val action = if (paused) RESUME else PAUSE
        val intent = Intent(this, OtaDownloadService::class.java).setAction(action)
        val pending = if (openAppToResume) openApp() else if (paused) PendingIntent.getForegroundService(this, 1, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
            else PendingIntent.getService(this, 2, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val fraction = progress.fraction
        return NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_update)
            .setContentTitle(if (paused) "Sanad update paused" else "Updating Sanad")
            .setContentText(progress.display.replace('\n', ' '))
            .setStyle(NotificationCompat.BigTextStyle().bigText(progress.display))
            .setContentIntent(openApp()).setOnlyAlertOnce(true).setOngoing(!paused)
            .setProgress(if (paused) 0 else 100, if (paused) 0 else ((fraction ?: 0f) * 100).toInt(), !paused && fraction == null)
            .addAction(0, if (openAppToResume) "Open Sanad" else if (paused) "Resume" else "Pause", pending).build()
    }
    private fun finishNotification() {
        if (OtaDownloads.uiVisible) stopForeground(STOP_FOREGROUND_REMOVE)
        else {
            stopForeground(STOP_FOREGROUND_DETACH)
            manager.notify(NOTIFICATION_ID, NotificationCompat.Builder(this, CHANNEL)
                .setSmallIcon(R.drawable.ic_update).setContentTitle("Sanad update downloaded")
                .setContentText("Tap to open Sanad").setContentIntent(openApp()).setAutoCancel(true).setOnlyAlertOnce(true).build())
        }
    }
    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }
}
