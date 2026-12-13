package com.sanad.host

import android.os.Bundle
import android.os.Handler
import android.os.Looper
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AppCompatActivity
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.lifecycle.lifecycleScope
import com.sanad.runtime.HostUpdates
import com.sanad.runtime.OtaCoordinator
import com.sanad.runtime.OtaStore
import com.sanad.runtime.OtaUpdater
import kotlinx.coroutines.*
import kotlinx.coroutines.sync.withLock
import java.io.File

/** Installed shell only. No feature classes or models are bundled here. */
class MainActivity : AppCompatActivity() {
    companion object { private var recoveryChecked = false }
    private val store by lazy { OtaStore(File(filesDir, "ota")) }
    private var ready by mutableStateOf<FeatureLoader.Loaded?>(null)
    private var message by mutableStateOf("Checking for updates…")
    private var progress by mutableStateOf<Float?>(null)
    private var error by mutableStateOf(false)
    private var updating: Job? = null
    private var lastCheck = 0L

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        if (!recoveryChecked) { store.recoverInterruptedTrial(); recoveryChecked = true }
        setContent {
            MaterialTheme(colorScheme = lightColorScheme(primary = Color(0xFF0B7367))) {
                val loaded = ready
                if (loaded == null) UpdateScreen(message, progress, error) { updating?.cancel(); updating = null; checkUpdates() }
                else key(loaded.release) {
                    loaded.entry.Content(loaded.context)
                    // A module must render successfully before its trial is committed.
                    LaunchedEffect(loaded.release) {
                        delay(3000)
                        withContext(Dispatchers.IO) { store.healthy() }
                    }
                }
            }
        }
        HostUpdates.checkWhileIdle = {
            if (ready != null && android.os.SystemClock.elapsedRealtime() - lastCheck > 15 * 60 * 1000) {
                ready = null
                viewModelStore.clear()
                checkUpdates()
            }
        }
        checkUpdates()
    }
    override fun onDestroy() {
        HostUpdates.checkWhileIdle = null
        super.onDestroy()
    }
    private fun checkUpdates() {
        if (updating?.isActive == true) return
        updating = lifecycleScope.launch {
            var failures = 0
            while (isActive) {
                try {
                    error = false
                    val loaded = withContext(Dispatchers.IO) {
                        OtaCoordinator.mutex.withLock {
                            var lastProgress = 0L
                            val manifest = OtaUpdater(store).prepare { text, fraction ->
                                val now = android.os.SystemClock.elapsedRealtime()
                                if (fraction == null || fraction == 1f || now - lastProgress > 150) {
                                    lastProgress = now
                                    Handler(Looper.getMainLooper()).post { message = text; progress = fraction }
                                }
                            }
                            Handler(Looper.getMainLooper()).post { message = "Starting Sanad…"; progress = null }
                            val changed = store.active()?.module?.sha256 != manifest.module.sha256 || store.active()?.json != manifest.json
                            if (changed) store.activate(manifest)
                            try { FeatureLoader(this@MainActivity, store).load(manifest) }
                            catch (failure: Throwable) { store.reject(manifest); throw failure }
                        }
                    }
                    lastCheck = android.os.SystemClock.elapsedRealtime()
                    ready = loaded
                    break
                } catch (cancelled: CancellationException) { throw cancelled }
                catch (failure: Throwable) {
                    error = true
                    progress = null
                    message = (failure.message ?: "Unable to prepare Sanad") + "\n\nAn internet connection and all required updates are needed before using the app. Retrying automatically…"
                    failures++
                    delay(minOf(60000L, 5000L * failures))
                }
            }
        }
    }
}

@Composable
private fun UpdateScreen(message: String, progress: Float?, error: Boolean, retry: () -> Unit) {
    Surface(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing).padding(28.dp),
            verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
            Text("Sanad", style = MaterialTheme.typography.headlineLarge)
            Spacer(Modifier.height(20.dp))
            Text("Preparing your app", style = MaterialTheme.typography.titleLarge)
            Spacer(Modifier.height(24.dp))
            if (progress == null) LinearProgressIndicator(Modifier.fillMaxWidth())
            else LinearProgressIndicator(progress = { progress }, modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(18.dp))
            Text(message, style = MaterialTheme.typography.bodyMedium)
            if (error) { Spacer(Modifier.height(16.dp)); TextButton(onClick = retry) { Text("Retry") } }
        }
    }
}
