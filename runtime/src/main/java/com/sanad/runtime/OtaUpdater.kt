package com.sanad.runtime

import java.io.File

class OtaUpdater(private val store: OtaStore, private val drive: DriveTransport = DriveTransport()) {
    /** Runs on IO dispatcher. No activation occurs before ALL required objects verify. */
    fun prepare(progress: (String, Float?) -> Unit): OtaManifest {
        progress("Checking for updates…", null)
        val manifest = OtaManifest.parse(drive.manifest())
        val old = store.active()
        require(old == null || manifest.sequence >= old.sequence) { "The update index is older than the installed release" }
        require(old == null || manifest.sequence != old.sequence || manifest.json == old.json) { "An existing release was modified; publish a new release number" }
        require(!store.isRejected(manifest)) { "The latest update failed its startup check. Waiting for a corrected release." }
        val total = manifest.files.sumOf { it.bytes }
        var finished = 0L
        for (item in manifest.files) {
            if (!store.complete(item)) {
                val part = File(store.objects, item.objectName + ".part")
                val needed = (item.bytes - part.length()).coerceAtLeast(0) + 128L * 1024 * 1024
                require(store.root.usableSpace >= needed) { "More phone storage is needed to download the required update" }
                drive.download(item, part) { bytes ->
                    progress("Downloading ${item.path}\n${formatBytes(finished + bytes)} / ${formatBytes(total)}", (finished + bytes).toFloat() / total)
                }
                if (!store.verify(item, part)) {
                    part.delete()
                    error("A downloaded file failed verification. It will be downloaded again.")
                }
                store.seal(item, part)
            }
            finished += item.bytes
            progress("Preparing Sanad… ${formatBytes(finished)} / ${formatBytes(total)}", finished.toFloat() / total)
        }
        return manifest
    }
    companion object {
        fun formatBytes(value: Long): String = if (value >= 1024L * 1024 * 1024) "%.2f GB".format(value.toDouble() / (1024L * 1024 * 1024)) else "%.1f MB".format(value.toDouble() / (1024L * 1024))
    }
}
