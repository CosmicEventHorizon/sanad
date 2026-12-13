package com.sanad.runtime

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.Rule
import org.junit.rules.TemporaryFolder
import java.io.File

class OtaUpdaterTest {
    @get:Rule val temp = TemporaryFolder()
    private val contents = linkedMapOf("feature.apk" to "compiled feature", "models/test.onnx" to "model bytes",
        "forms/form_1/spec.json" to "form definition")
    private fun manifest(sequence: Long = 1, values: Map<String, String> = contents): String {
        val files = JSONArray()
        for ((path, body) in values) {
            val f = temp.newFile(); f.writeText(body)
            files.put(JSONObject().put("path", path).put("sha256", OtaStore.sha256(f)).put("bytes", f.length()).put("drive_id", "public_file_id_" + files.length()))
        }
        return JSONObject().put("schema", 1).put("release", "test-$sequence").put("sequence", sequence)
            .put("min_host_api", 1).put("max_host_api", 1).put("files", files).toString()
    }
    private class FakeDrive(var index: String, val contents: Map<String, String>) : DriveTransport() {
        var downloads = 0
        var failOnce = false
        var corrupt = false
        var resumedFrom = -1L
        override fun manifest() = index
        override fun download(item: OtaFile, part: File, progress: (Long) -> Unit) {
            downloads++
            val bytes = contents.getValue(item.path).toByteArray()
            if (failOnce) {
                failOnce = false
                part.writeBytes(bytes.copyOfRange(0, 3))
                throw java.io.IOException("Disconnected")
            }
            resumedFrom = part.length()
            java.io.FileOutputStream(part, true).use { it.write(bytes, part.length().toInt(), bytes.size - part.length().toInt()) }
            if (corrupt) part.writeBytes(ByteArray(bytes.size))
            progress(part.length())
        }
    }
    @Test fun featuresStayLockedUntilEveryFileIsReady() {
        val store = OtaStore(temp.newFolder())
        val drive = FakeDrive(manifest(), contents).apply { failOnce = true }
        assertThrows(java.io.IOException::class.java) { OtaUpdater(store, drive).prepare { _, _ -> } }
        assertNull(store.active())
        assertFalse(store.current.exists())
        assertEquals(3L, File(store.objects, OtaManifest.parse(drive.index).module.objectName + ".part").length())
        val release = OtaUpdater(store, drive).prepare { _, _ -> }
        assertNull(store.active()) // Preparing alone never activates.
        store.activate(release)
        assertEquals("test-1", store.active()!!.release)
        assertTrue(release.files.all(store::complete))
    }
    @Test fun progressCountsOnlyNewFilesAndResumesSavedBytes() {
        val store = OtaStore(temp.newFolder())
        val first = FakeDrive(manifest(), contents)
        store.activate(OtaUpdater(store, first).prepare { _, _ -> }); store.healthy()
        val changed = contents + ("feature.apk" to "a new compiled feature")
        val next = FakeDrive(manifest(2, changed), changed).apply { failOnce = true }
        assertThrows(java.io.IOException::class.java) { OtaUpdater(store, next).prepareDetailed { } }
        val seen = mutableListOf<UpdateProgress>()
        OtaUpdater(store, next).prepareDetailed(seen::add)
        val determinate = seen.filterNot { it.indeterminate }
        assertEquals(3L, determinate.first().completedBytes)
        assertTrue(determinate.all { it.totalBytes == changed.getValue("feature.apk").toByteArray().size.toLong() })
        assertEquals(1f, determinate.last().fraction!!, 0f)
    }
    @Test fun unchangedReleaseHasNoDownloadBytes() {
        val store = OtaStore(temp.newFolder())
        val drive = FakeDrive(manifest(), contents)
        store.activate(OtaUpdater(store, drive).prepare { _, _ -> }); store.healthy()
        val next = FakeDrive(drive.index, contents)
        val seen = mutableListOf<UpdateProgress>()
        OtaUpdater(store, next).prepareDetailed(seen::add)
        assertEquals(0, next.downloads)
        assertTrue(seen.filterNot { it.indeterminate }.all { it.totalBytes == 0L })
    }
    @Test fun sharedContentObjectsAreNotDownloadedOrCountedTwice() {
        val store = OtaStore(temp.newFolder())
        val duplicate = contents + ("models/shared-copy.onnx" to contents.getValue("models/test.onnx"))
        val drive = FakeDrive(manifest(values = duplicate), duplicate)
        val seen = mutableListOf<UpdateProgress>()
        OtaUpdater(store, drive).prepareDetailed(seen::add)
        assertEquals(contents.size, drive.downloads)
        assertEquals(contents.values.sumOf { it.toByteArray().size }.toLong(), seen.last().totalBytes)
    }
    @Test fun corruptedDownloadsAreDeletedAndNeverActivated() {
        val store = OtaStore(temp.newFolder())
        val drive = FakeDrive(manifest(), contents).apply { corrupt = true }
        assertThrows(IllegalStateException::class.java) { OtaUpdater(store, drive).prepare { _, _ -> } }
        assertNull(store.active())
        assertFalse(store.objects.listFiles()!!.any { it.name.endsWith(".part") })
    }
    @Test fun unchangedModelsAreReusedWhenCodeChanges() {
        val store = OtaStore(temp.newFolder())
        val first = FakeDrive(manifest(), contents)
        store.activate(OtaUpdater(store, first).prepare { _, _ -> }); store.healthy()
        val changed = contents + ("feature.apk" to "new compiled feature")
        val second = FakeDrive(manifest(2, changed), changed)
        val release = OtaUpdater(store, second).prepare { _, _ -> }
        assertEquals(1, second.downloads)
        store.activate(release)
        assertEquals("test-2", store.active()!!.release)
        assertTrue(store.previous.exists())
    }
    @Test fun crashedTrialRollsBackAndBadModuleIsQuarantined() {
        val store = OtaStore(temp.newFolder())
        store.activate(OtaUpdater(store, FakeDrive(manifest(), contents)).prepare { _, _ -> }); store.healthy()
        val changed = contents + ("feature.apk" to "broken module")
        val update = OtaUpdater(store, FakeDrive(manifest(2, changed), changed)).prepare { _, _ -> }
        store.activate(update)
        store.recoverInterruptedTrial()
        assertEquals("test-1", store.active()!!.release)
        assertTrue(store.isRejected(update))
        assertThrows(IllegalArgumentException::class.java) { OtaUpdater(store, FakeDrive(update.json, changed)).prepare { _, _ -> } }
    }
    @Test fun missingModelIsDownloadedAgain() {
        val store = OtaStore(temp.newFolder())
        val drive = FakeDrive(manifest(), contents)
        val release = OtaUpdater(store, drive).prepare { _, _ -> }; store.activate(release); store.healthy()
        store.file(release.files.first { it.path.endsWith(".onnx") }).delete()
        val next = FakeDrive(drive.index, contents)
        OtaUpdater(store, next).prepare { _, _ -> }
        assertEquals(1, next.downloads)
    }
    @Test fun oldAndModifiedReleaseNumbersAreRejected() {
        val store = OtaStore(temp.newFolder())
        val index = manifest(2)
        store.activate(OtaUpdater(store, FakeDrive(index, contents)).prepare { _, _ -> }); store.healthy()
        assertThrows(IllegalArgumentException::class.java) { OtaUpdater(store, FakeDrive(manifest(1), contents)).prepare { _, _ -> } }
        val changed = JSONObject(index).put("release", "changed-same-sequence").toString()
        assertThrows(IllegalArgumentException::class.java) { OtaUpdater(store, FakeDrive(changed, contents)).prepare { _, _ -> } }
    }
    @Test fun incompatibleHostAndUnsafePathsAreRejected() {
        val index = manifest()
        assertThrows(IllegalArgumentException::class.java) { OtaManifest.parse(JSONObject(index).put("min_host_api", 2).toString()) }
        for (path in listOf("../model", "/model", "models/../../secret", "models//a", "models/./a", "models/\\a")) assertFalse(OtaManifest.safePath(path))
        val obj = JSONObject(index)
        obj.getJSONArray("files").getJSONObject(1).put("path", "models/../../secret")
        assertThrows(IllegalArgumentException::class.java) { OtaManifest.parse(obj.toString()) }
    }
    @Test fun duplicateManifestAndMissingModelsAreRejected() {
        val index = JSONObject(manifest())
        index.getJSONArray("files").getJSONObject(2).put("path", "feature.apk")
        assertThrows(IllegalArgumentException::class.java) { OtaManifest.parse(index.toString()) }
        val noModel = contents.filterKeys { !it.endsWith(".onnx") }
        assertThrows(IllegalArgumentException::class.java) { OtaManifest.parse(manifest(values = noModel)) }
    }
    @Test fun publicFolderManifestIsFoundAndDuplicatesFail() {
        val html = """<tr data-id="public_manifest_id"><td aria-label="latest.json Shared">latest.json</td></tr>"""
        assertEquals("public_manifest_id", DriveTransport.findManifestId(html))
        assertThrows(IllegalArgumentException::class.java) { DriveTransport.findManifestId(html + html) }
        assertThrows(IllegalArgumentException::class.java) { DriveTransport.findManifestId("<html>Sign in</html>") }
    }
    @Test fun largeDriveDownloadConfirmationIsFollowedOnlyToDrive() {
        val form = """<form id="download-form" action="https://drive.usercontent.google.com/download" method="get"><input type="hidden" name="id" value="model_123"><input name="confirm" value="t"><input name="uuid" value="abc&amp;def"></form>"""
        val url = DriveTransport.confirmationUrl(form)!!
        assertTrue(url.startsWith("https://drive.usercontent.google.com/download?"))
        assertTrue(url.contains("uuid=abc%26def"))
        assertNull(DriveTransport.confirmationUrl(form.replace("drive.usercontent.google.com", "example.com")))
    }
}
