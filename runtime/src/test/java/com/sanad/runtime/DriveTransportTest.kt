package com.sanad.runtime

import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.net.HttpURLConnection
import java.net.URI
import java.net.URL
import java.io.ByteArrayInputStream

class DriveTransportTest {
    @get:Rule val temp = TemporaryFolder()
    private class Response(code: Int, val body: String, val mime: String = "application/octet-stream",
        val headers: Map<String, String> = emptyMap()) : HttpURLConnection(URL("https://drive.google.com/")) {
        init { responseCode = code }
        override fun connect() {}
        override fun disconnect() {}
        override fun usingProxy() = false
        override fun getInputStream() = ByteArrayInputStream(body.toByteArray())
        override fun getContentType() = mime
        override fun getHeaderField(name: String) = headers[name]
        override fun getHeaderFields(): Map<String, List<String>> = emptyMap()
        override fun getContentLengthLong() = body.toByteArray().size.toLong()
    }
    private class Transport(cache: java.io.File? = null, val response: (URI) -> Response) : DriveTransport(cache) {
        val connections = mutableListOf<Response>()
        override fun connect(uri: URI): HttpURLConnection = response(uri).also { connections.add(it) }
    }
    private val item = OtaFile("models/test.onnx", "a".repeat(64), 9, "public_model_id")
    @Test fun partialDownloadUsesRangeAndAppends() {
        val part = temp.newFile().apply { writeText("123") }
        val transport = Transport { Response(206, "456789", headers = mapOf("Content-Range" to "bytes 3-8/9")) }
        transport.download(item, part) {}
        assertEquals("123456789", part.readText())
        assertEquals("bytes=3-", transport.connections.single().getRequestProperty("Range"))
    }
    @Test fun serverIgnoringRangeRestartsRatherThanAppending() {
        val part = temp.newFile().apply { writeText("123") }
        Transport { Response(200, "123456789") }.download(item, part) {}
        assertEquals("123456789", part.readText())
    }
    @Test fun wrongContentRangeIsRejected() {
        val part = temp.newFile().apply { writeText("123") }
        assertThrows(IllegalArgumentException::class.java) {
            Transport { Response(206, "123456789", headers = mapOf("Content-Range" to "bytes 0-8/9")) }.download(item, part) {}
        }
        assertEquals("123", part.readText())
    }
    @Test fun incompleteResponseKeepsBytesForNextAttempt() {
        val part = temp.newFile()
        assertThrows(IllegalArgumentException::class.java) { Transport { Response(200, "123") }.download(item, part) {} }
        assertEquals("123", part.readText())
    }
    @Test fun largeFileConfirmationIsAutomatic() {
        val form = """<form id="download-form" action="https://drive.usercontent.google.com/download"><input name="id" value="public_model_id"><input name="confirm" value="t"></form>"""
        val transport = Transport { uri -> if (uri.host == "drive.google.com") Response(200, form, "text/html") else Response(200, "123456789") }
        val part = temp.newFile()
        transport.download(item, part) {}
        assertEquals(2, transport.connections.size)
        assertEquals("123456789", part.readText())
    }
    @Test fun unavailablePublicFileAndQuotaErrorsNeverProduceModelFiles() {
        for (response in listOf(Response(200, "<html>Sign in</html>", "text/html"), Response(429, "quota"))) {
            val part = temp.newFile()
            assertThrows(java.io.IOException::class.java) { Transport { response }.download(item, part) {} }
            assertEquals(0L, part.length())
        }
    }
    @Test fun folderLookupDownloadsExactlyOneLatestManifest() {
        val page = """<tr data-id="manifest_public_id"><td aria-label="latest.json Shared">latest.json</td></tr>"""
        val transport = Transport { uri -> if (uri.path.startsWith("/drive/folders/")) Response(200, page, "text/html") else Response(200, "{index}", "application/json") }
        assertEquals("{index}", transport.manifest())
        assertEquals(2, transport.connections.size)
    }
    @Test fun laterChecksFetchOnlyTheSmallManifestWithoutListingTheFolderAgain() {
        val cache = temp.newFile()
        val page = """<tr data-id="manifest_public_id"><td aria-label="latest.json Shared">latest.json</td></tr>"""
        val first = Transport(cache) { uri -> if (uri.path.startsWith("/drive/folders/")) Response(200, page, "text/html") else Response(200, "{index}", "application/json") }
        assertEquals("{index}", first.manifest())
        val next = Transport(cache) { uri ->
            assertFalse(uri.path.startsWith("/drive/folders/"))
            Response(200, "{updated index}", "application/json")
        }
        assertEquals("{updated index}", next.manifest())
        assertEquals(1, next.connections.size)
    }
    @Test fun deletedManifestIsRediscoveredAndQuotaErrorsDoNotFetchTheFolderAgain() {
        val cache = temp.newFile().apply { writeText("old_manifest_id") }
        val page = """<tr data-id="new_manifest_id"><td aria-label="latest.json Shared">latest.json</td></tr>"""
        val transport = Transport(cache) { uri -> when {
            uri.query.orEmpty().contains("old_manifest_id") -> Response(404, "gone")
            uri.path.startsWith("/drive/folders/") -> Response(200, page, "text/html")
            else -> Response(200, "{index}", "application/json")
        } }
        assertEquals("{index}", transport.manifest())
        assertEquals("new_manifest_id", cache.readText())
        val quota = Transport(cache) { Response(429, "quota") }
        assertThrows(java.io.IOException::class.java) { quota.manifest() }
        assertEquals(1, quota.connections.size)
    }

}
