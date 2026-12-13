package com.sanad.runtime

import java.io.File
import java.security.MessageDigest
import java.nio.file.Files
import java.nio.file.StandardCopyOption

/** Content-addressed storage: unchanged multi-GB weights are reused across releases. */
class OtaStore(val root: File) {
    val objects = File(root, "objects").apply { mkdirs() }
    val current = File(root, "current.json")
    val previous = File(root, "previous.json")
    val trial = File(root, "trial.json")
    val failed = File(root, "failed.json")
    fun file(item: OtaFile): File = File(objects, item.objectName)
    fun complete(item: OtaFile): Boolean = file(item).isFile && file(item).length() == item.bytes &&
        File(objects, item.objectName + ".verified").readTextOrNull() == item.sha256
    fun verify(item: OtaFile, source: File): Boolean = source.length() == item.bytes && sha256(source) == item.sha256
    fun seal(item: OtaFile, part: File) {
        require(verify(item, part)) { "Download verification failed: ${item.path}" }
        Files.move(part.toPath(), file(item).toPath(), StandardCopyOption.REPLACE_EXISTING)
        check(file(item).setReadOnly()) { "Unable to protect downloaded file" }
        atomicWrite(File(objects, item.objectName + ".verified"), item.sha256)
    }
    fun activate(manifest: OtaManifest) {
        require(manifest.files.all(::complete)) { "Required files are incomplete" }
        if (current.exists() && current.readText() != manifest.json) atomicWrite(previous, current.readText())
        atomicWrite(trial, manifest.json)
        atomicWrite(current, manifest.json)
    }
    fun healthy() {
        trial.delete()
        val retained = listOfNotNull(active(), previous.readTextOrNull()?.let { runCatching { OtaManifest.parse(it) }.getOrNull() })
            .flatMap { it.files }.map { it.objectName }.toSet()
        objects.listFiles().orEmpty().filter { candidate ->
            candidate.name.removeSuffix(".verified") !in retained && !candidate.name.endsWith(".part")
        }.forEach { it.delete() }
    }
    fun recoverInterruptedTrial() {
        if (!trial.exists()) return
        atomicWrite(failed, trial.readText())
        if (previous.exists()) atomicWrite(current, previous.readText()) else current.delete()
        trial.delete()
    }
    fun reject(manifest: OtaManifest) {
        atomicWrite(failed, manifest.json)
        if (trial.exists()) recoverInterruptedTrial()
    }
    fun isRejected(manifest: OtaManifest): Boolean = failed.readTextOrNull()?.let {
        runCatching { OtaManifest.parse(it).let { bad -> bad.sequence == manifest.sequence && bad.module.sha256 == manifest.module.sha256 } }.getOrDefault(false)
    } ?: false
    fun active(): OtaManifest? = current.readTextOrNull()?.let { runCatching { OtaManifest.parse(it) }.getOrNull() }
    companion object {
        fun sha256(file: File): String {
            val digest = MessageDigest.getInstance("SHA-256")
            file.inputStream().buffered().use { input ->
                val buffer = ByteArray(1024 * 1024)
                while (true) { val n = input.read(buffer); if (n < 0) break; digest.update(buffer, 0, n) }
            }
            return digest.digest().joinToString("") { "%02x".format(it) }
        }
        fun atomicWrite(file: File, text: String) {
            file.parentFile?.mkdirs()
            val temp = File(file.parentFile, file.name + ".tmp")
            temp.outputStream().use { it.write(text.toByteArray(Charsets.UTF_8)); it.fd.sync() }
            Files.move(temp.toPath(), file.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING)
        }
    }
}
private fun File.readTextOrNull() = if (isFile) readText() else null
