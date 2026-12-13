package com.sanad.host

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.sanad.runtime.HostUpdates
import com.sanad.runtime.OtaCoordinator
import com.sanad.runtime.OtaStore
import kotlinx.coroutines.*
import kotlinx.coroutines.sync.withLock
import java.io.File

/** Installed shell only. Transfers belong to the service, not this Activity. */
class MainActivity : AppCompatActivity() {
    companion object { private var recoveryChecked = false }
    private val store by lazy { OtaStore(File(filesDir, "ota")) }
    private val notificationPermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        if (!recoveryChecked) { store.recoverInterruptedTrial(); recoveryChecked = true }
        setContent {
            val download by OtaDownloads.state.collectAsStateWithLifecycle()
            val completed = download as? DownloadState.Downloaded
            var loaded by remember { mutableStateOf<FeatureLoader.Loaded?>(null) }
            var loadError by remember { mutableStateOf(false) }
            LaunchedEffect(completed?.manifest?.json) {
                loaded = null
                loadError = false
                if (completed != null) {
                    try {
                        loaded = withContext(Dispatchers.IO) {
                            OtaCoordinator.mutex.withLock {
                                val manifest = completed.manifest
                                if (store.active()?.json != manifest.json) store.activate(manifest)
                                try { FeatureLoader(this@MainActivity, store).load(manifest) }
                                catch (failure: Exception) { store.reject(manifest); throw failure }
                            }
                        }
                    } catch (cancelled: CancellationException) { throw cancelled }
                    catch (_: Exception) { loadError = true }
                }
            }
            MaterialTheme(colorScheme = lightColorScheme(primary = Color(0xFF0B7367))) {
                val entry = loaded
                if (entry == null) UpdateScreen(download, loadError,
                    onPause = { OtaDownloadService.pause(this) },
                    onResume = { OtaDownloadService.resume(this) },
                    onRetry = { OtaDownloadService.start(this, retry = true) })
                else key(entry.release) {
                    entry.entry.Content(entry.context)
                    LaunchedEffect(entry.release) {
                        delay(3000)
                        withContext(Dispatchers.IO) { store.healthy() }
                    }
                }
            }
        }
        HostUpdates.checkWhileIdle = {
            val ready = OtaDownloads.state.value as? DownloadState.Downloaded
            if (ready != null && android.os.SystemClock.elapsedRealtime() - ready.checkedAt > 15 * 60 * 1000) {
                OtaDownloadService.start(this, retry = true)
            }
        }
        val current = OtaDownloads.state.value
        if (current == DownloadState.Idle || current is DownloadState.Running) OtaDownloadService.start(this)
        val settings = getSharedPreferences("ota_download", MODE_PRIVATE)
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED &&
            !settings.getBoolean("notification_permission_requested", false)) {
            settings.edit().putBoolean("notification_permission_requested", true).apply()
            notificationPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }
    override fun onStart() { super.onStart(); OtaDownloads.uiVisible = true }
    override fun onStop() { OtaDownloads.uiVisible = false; super.onStop() }
    override fun onDestroy() { HostUpdates.checkWhileIdle = null; super.onDestroy() }
}

@Composable
private fun UpdateScreen(state: DownloadState, loadError: Boolean, onPause: () -> Unit, onResume: () -> Unit, onRetry: () -> Unit) {
    val progress = when (state) {
        is DownloadState.Running -> state.progress
        is DownloadState.Paused -> state.progress
        else -> null
    }
    val fraction = progress?.fraction ?: if (state is DownloadState.Paused) 0f else null
    Surface(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing).padding(28.dp),
            verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
            Text("Sanad", style = MaterialTheme.typography.headlineLarge)
            Spacer(Modifier.height(20.dp))
            Text("Preparing your app", style = MaterialTheme.typography.titleLarge)
            Spacer(Modifier.height(24.dp))
            if (fraction == null) LinearProgressIndicator(Modifier.fillMaxWidth())
            else LinearProgressIndicator(progress = { fraction }, modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(18.dp))
            Text(when {
                loadError -> "This update could not start. Please retry or wait for a corrected update."
                state is DownloadState.Paused -> state.reason
                state is DownloadState.Downloaded -> "Starting Sanad…"
                else -> progress?.display ?: "Checking for updates…"
            }, style = MaterialTheme.typography.bodyMedium)
            Spacer(Modifier.height(12.dp))
            when {
                loadError -> TextButton(onClick = onRetry) { Text("Retry") }
                state is DownloadState.Paused -> Button(onClick = onResume) { Text("Resume download") }
                state is DownloadState.Running -> {
                    Text("You can leave the app. Downloads continue in the background.", style = MaterialTheme.typography.bodySmall)
                    TextButton(onClick = onPause) { Text("Pause download") }
                }
            }
        }
    }
}
