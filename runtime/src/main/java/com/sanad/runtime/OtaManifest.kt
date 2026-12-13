package com.sanad.runtime

import org.json.JSONObject

const val HOST_API = 1
const val DRIVE_FOLDER = "1Y-L3LHy8uOTL13ETE94dcEdym1A3BFpv"
const val FEATURE_ENTRY = "com.sanad.app.OtaFeatureEntry"

data class OtaFile(val path: String, val sha256: String, val bytes: Long, val fileId: String) {
    val objectName: String get() = sha256 + if (path == "feature.apk") ".apk" else ".bin"
}

data class OtaManifest(val release: String, val sequence: Long, val minHost: Int, val maxHost: Int,
    val files: List<OtaFile>, val json: String) {
    val module: OtaFile get() = files.single { it.path == "feature.apk" }

    companion object {
        fun parse(json: String): OtaManifest {
            val root = JSONObject(json)
            require(root.getInt("schema") == 1) { "Unsupported update format" }
            val release = root.getString("release")
            require(Regex("[A-Za-z0-9][A-Za-z0-9._-]{0,79}").matches(release)) { "Invalid release name" }
            val sequence = root.getLong("sequence")
            require(sequence > 0)
            val min = root.getInt("min_host_api")
            val max = root.getInt("max_host_api")
            require(min <= HOST_API && max >= HOST_API) { "This update requires a newer installed Sanad app" }
            val array = root.getJSONArray("files")
            require(array.length() in 2..10000)
            val entries = (0 until array.length()).map { index ->
                val item = array.getJSONObject(index)
                val path = item.getString("path")
                require(safePath(path)) { "Invalid update path" }
                require(path == "feature.apk" || path.startsWith("models/") || path.startsWith("forms/") || path.startsWith("config/"))
                val hash = item.getString("sha256")
                require(Regex("[0-9a-f]{64}").matches(hash)) { "Invalid checksum" }
                val bytes = item.getLong("bytes")
                require(bytes in 1..(4L * 1024 * 1024 * 1024)) { "Invalid file size" }
                val id = item.getString("drive_id")
                require(Regex("[A-Za-z0-9_-]{10,200}").matches(id)) { "Missing Drive file ID" }
                OtaFile(path, hash, bytes, id)
            }
            require(entries.map { it.path }.distinct().size == entries.size) { "Duplicate file path" }
            require(entries.count { it.path == "feature.apk" } == 1) { "Feature module is required" }
            require(entries.any { it.path.startsWith("models/") && it.path.endsWith(".onnx") }) { "Model files are required" }
            require(entries.any { it.path.startsWith("forms/") && it.path.endsWith("/spec.json") }) { "Form definitions are required" }
            return OtaManifest(release, sequence, min, max, entries, json)
        }

        fun safePath(path: String): Boolean = path.isNotBlank() && !path.startsWith("/") &&
            !path.contains('\\') && path.split('/').all { it.isNotBlank() && it != "." && it != ".." } &&
            path.none { it.code < 32 }
    }
}
