package com.sanad.runtime

import java.io.File

data class UpdateProgress(val message: String, val completedBytes: Long = 0, val totalBytes: Long = 0, val indeterminate: Boolean = true) {
    val fraction: Float? get() = if (indeterminate) null else if (totalBytes == 0L) 1f else (completedBytes.toDouble() / totalBytes).toFloat().coerceIn(0f, 1f)
    val display: String get() = if (indeterminate || totalBytes == 0L) message else "$message\n${OtaUpdater.formatBytes(completedBytes)} / ${OtaUpdater.formatBytes(totalBytes)}"
}

class OtaUpdater(private val store: OtaStore, private val drive: DriveTransport = DriveTransport(File(store.root, "channel-manifest-id"))) {
    /** Retained API for existing feature modules and channel probes. */
    fun prepare(progress: (String, Float?) -> Unit): OtaManifest = prepareDetailed { progress(it.display, it.fraction) }

    /** Progress counts only missing objects; cached models never consume network again. */
    fun prepareDetailed(progress: (UpdateProgress) -> Unit): OtaManifest {
        progress(UpdateProgress("Checking for updates…"))
        val manifest = OtaManifest.parse(drive.manifest())
        val old = store.active()
        require(old == null || manifest.sequence >= old.sequence) { "The update index is older than the installed release" }
        require(old == null || manifest.sequence != old.sequence || manifest.json == old.json) { "An existing release was modified; publish a new release number" }
        require(!store.isRejected(manifest)) { "The latest update failed its startup check. Waiting for a corrected release." }
        val pending = manifest.files.distinctBy { it.objectName }.filterNot(store::complete)
        val total = pending.sumOf { it.bytes }
        val partials = pending.associateWith { item ->
            File(store.objects, item.objectName + ".part").length().coerceIn(0, item.bytes)
        }
        var completed = partials.values.sum()
        progress(UpdateProgress(if (pending.isEmpty()) "Your files are up to date" else "Downloading required files…", completed, total, false))
        for (item in pending) {
            if (Thread.currentThread().isInterrupted) throw InterruptedException("Update paused")
            val part = File(store.objects, item.objectName + ".part")
            val needed = (item.bytes - part.length()).coerceAtLeast(0) + 128L * 1024 * 1024
            require(store.root.usableSpace >= needed) { "More phone storage is needed to download the required update" }
            val base = completed - partials.getValue(item)
            drive.download(item, part) { bytes ->
                progress(UpdateProgress("Downloading required files…", base + bytes, total, false))
            }
            progress(UpdateProgress("Verifying downloaded files…", base + item.bytes, total, false))
            if (!store.verify(item, part)) {
                part.delete()
                error("A downloaded file failed verification. It will be downloaded again.")
            }
            store.seal(item, part)
            completed = base + item.bytes
        }
        progress(UpdateProgress("Download complete", total, total, false))
        return manifest
    }
    companion object {
        fun formatBytes(value: Long): String = if (value >= 1024L * 1024 * 1024) "%.2f GB".format(value.toDouble() / (1024L * 1024 * 1024)) else "%.1f MB".format(value.toDouble() / (1024L * 1024))
    }
}
