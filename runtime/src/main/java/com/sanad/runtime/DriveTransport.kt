package com.sanad.runtime

import java.io.File
import java.io.IOException
import java.net.CookieManager
import java.net.HttpURLConnection
import java.net.URI
import java.net.URLEncoder
import java.nio.charset.StandardCharsets

/** Anonymous public Drive downloads, including large-file confirmation and Range resume. */
open class DriveTransport(private val manifestCache: File? = null) {
    private val cookies = CookieManager()
    protected open fun connect(uri: URI): HttpURLConnection = uri.toURL().openConnection() as HttpURLConnection
    open fun manifest(): String {
        val cached = runCatching { manifestCache?.takeIf { it.isFile }?.readText()?.trim() }.getOrNull()
            ?.takeIf { Regex("[A-Za-z0-9_-]{10,200}").matches(it) }
        if (cached != null) {
            try { return text(downloadUrl(cached)) }
            catch (failure: DriveHttpException) {
                if (failure.code !in setOf(403, 404)) throw failure
            }
        }
        val page = text("https://drive.google.com/drive/folders/$DRIVE_FOLDER?usp=sharing&sanad=${System.currentTimeMillis()}")
        val id = findManifestId(page)
        val body = text(downloadUrl(id))
        manifestCache?.let { OtaStore.atomicWrite(it, id) }
        return body
    }
    open fun download(item: OtaFile, part: File, progress: (Long) -> Unit) {
        part.parentFile?.mkdirs()
        if (part.length() > item.bytes) part.delete()
        if (part.length() == item.bytes) return
        val offset = part.length()
        val response = binary(downloadUrl(item.fileId), offset)
        try {
            val append = response.responseCode == 206 && offset > 0
            if (response.responseCode == 206) {
                require(response.getHeaderField("Content-Range")?.startsWith("bytes $offset-") == true) { "Invalid resumed download" }
            }
            var written = if (append) offset else 0L
            part.outputStreamAppend(append).use { output ->
                response.inputStream.use { input ->
                    val buffer = ByteArray(256 * 1024)
                    while (true) {
                        if (Thread.currentThread().isInterrupted) throw IOException("Download interrupted")
                        val count = input.read(buffer)
                        if (count < 0) break
                        written += count
                        require(written <= item.bytes) { "Unexpected download size for ${item.path}" }
                        output.write(buffer, 0, count)
                        progress(written)
                    }
                }
                output.fd.sync()
            }
            require(written == item.bytes) { "Download interrupted; it will resume automatically" }
        } finally { response.disconnect() }
    }
    private fun text(url: String): String {
        val response = binary(url, 0, allowHtml = url.contains("/drive/folders/"))
        try {
            require(response.contentLengthLong <= 4 * 1024 * 1024) { "Update index is too large" }
            return response.inputStream.use {
                val bytes = it.readLimited(4 * 1024 * 1024)
                require(bytes.size <= 4 * 1024 * 1024)
                String(bytes, StandardCharsets.UTF_8)
            }
        } finally { response.disconnect() }
    }
    private fun binary(url: String, offset: Long, allowHtml: Boolean = false): HttpURLConnection {
        var next = url
        repeat(12) {
            val uri = URI(next)
            require(uri.scheme == "https" && allowedHost(uri.host)) { "Invalid Drive download address" }
            val connection = connect(uri)
            connection.instanceFollowRedirects = false
            connection.connectTimeout = 20000
            connection.readTimeout = 45000
            connection.setRequestProperty("User-Agent", "Mozilla/5.0 SanadOTA/1")
            connection.setRequestProperty("Cache-Control", "no-cache")
            connection.setRequestProperty("Accept-Encoding", "identity")
            cookies.get(uri, emptyMap()).forEach { (key, values) -> connection.setRequestProperty(key, values.joinToString("; ")) }
            if (offset > 0) connection.setRequestProperty("Range", "bytes=$offset-")
            val code = connection.responseCode
            cookies.put(uri, connection.headerFields.filterKeys { it != null })
            if (code in listOf(301, 302, 303, 307, 308)) {
                next = uri.resolve(connection.getHeaderField("Location") ?: error("Missing redirect")).toString()
                connection.disconnect()
            } else {
                if (code != 200 && code != 206) {
                    connection.disconnect()
                    throw DriveHttpException(code)
                }
                if (!allowHtml && connection.contentType.orEmpty().contains("text/html")) {
                    val html = connection.inputStream.use { String(it.readLimited(1024 * 1024), StandardCharsets.UTF_8) }
                    connection.disconnect()
                    next = confirmationUrl(html) ?: throw IOException("Drive file is not publicly downloadable, or its download quota was reached")
                } else return connection
            }
        }
        throw IOException("Too many Drive redirects")
    }
    companion object {
        fun downloadUrl(id: String) = "https://drive.google.com/uc?export=download&id=$id"
        fun findManifestId(html: String): String {
            val rows = Regex("<tr\\b[^>]*data-id=[\"']([A-Za-z0-9_-]+)[\"'][^>]*>(.*?)</tr>", setOf(RegexOption.DOT_MATCHES_ALL, RegexOption.IGNORE_CASE))
            val matches = rows.findAll(html).filter {
                Regex("(?:aria-label=[\"']latest\\.json(?:[ \"'])|>latest\\.json<)", RegexOption.IGNORE_CASE).containsMatchIn(it.groupValues[2])
            }.map { it.groupValues[1] }.toList()
            require(matches.size == 1) { "The Drive folder must contain exactly one public latest.json file" }
            return matches.single()
        }
        fun confirmationUrl(html: String): String? {
            val form = Regex("<form\\b([^>]*)>(.*?)</form>", setOf(RegexOption.DOT_MATCHES_ALL, RegexOption.IGNORE_CASE)).findAll(html)
                .firstOrNull { attributes(it.groupValues[1])["id"] == "download-form" } ?: return null
            val action = attributes(form.groupValues[1])["action"] ?: return null
            val uri = URI(action)
            if (uri.scheme != "https" || !allowedHost(uri.host)) return null
            val params = Regex("<input\\b([^>]*)>", RegexOption.IGNORE_CASE).findAll(form.groupValues[2]).mapNotNull {
                val attrs = attributes(it.groupValues[1]); val name = attrs["name"] ?: return@mapNotNull null
                encode(name) + "=" + encode(attrs["value"].orEmpty())
            }.toList()
            return action + (if (action.contains('?')) "&" else "?") + params.joinToString("&")
        }
        private fun attributes(text: String): Map<String, String> = Regex("([A-Za-z_-]+)\\s*=\\s*[\"']([^\"']*)[\"']").findAll(text)
            .associate { it.groupValues[1].lowercase() to unescape(it.groupValues[2]) }
        private fun unescape(text: String) = text.replace("&amp;", "&").replace("&quot;", "\"").replace("&#39;", "'")
        private fun encode(text: String) = URLEncoder.encode(text, "UTF-8")
        private fun allowedHost(host: String?) = host in setOf("drive.google.com", "drive.usercontent.google.com", "docs.google.com") || host?.endsWith(".googleusercontent.com") == true
    }
}
private fun File.outputStreamAppend(append: Boolean) = java.io.FileOutputStream(this, append)

private fun java.io.InputStream.readLimited(limit: Int): ByteArray {
    val output = java.io.ByteArrayOutputStream()
    val buffer = ByteArray(8192)
    while (true) {
        val count = read(buffer)
        if (count < 0) break
        require(output.size() + count <= limit) { "Drive response is too large" }
        output.write(buffer, 0, count)
    }
    return output.toByteArray()
}

private class DriveHttpException(val code: Int) : IOException("Drive returned HTTP $code. Retrying automatically.")
