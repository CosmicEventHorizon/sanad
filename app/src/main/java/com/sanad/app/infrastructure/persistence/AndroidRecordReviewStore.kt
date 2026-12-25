package com.sanad.app.infrastructure.persistence

import android.content.Context
import android.util.AtomicFile
import com.sanad.app.domain.service.IRecordReviewStore
import com.sanad.app.domain.service.RecordReview
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileNotFoundException
import java.security.MessageDigest

/** Local review metadata; the relational schema and original scans stay unchanged.
 * TODO(sync-review-readings): back up unrepresentable readings to private Storage.
 * Remote typed columns remain null for these readings; original scans already sync.
 */
class AndroidRecordReviewStore(context:Context): IRecordReviewStore {
    private val root=File(context.filesDir,"record-review")
    private val mutex=Mutex()
    private fun file(id:String):AtomicFile {
        val key=MessageDigest.getInstance("SHA-256").digest(id.toByteArray()).joinToString(""){"%02x".format(it)}
        return AtomicFile(File(root,"$key.json"))
    }
    override suspend fun read(recordId:String):RecordReview? = withContext(Dispatchers.IO) { mutex.withLock {
        val target=file(recordId)
        val input=try { target.openRead() } catch (_:FileNotFoundException) { return@withLock null }
        val json=JSONObject(input.bufferedReader().use { it.readText() })
        fun keys(name:String)=json.getJSONArray(name).let { a->(0 until a.length()).map { a.getString(it) }.toSet() }
        val raw=json.getJSONObject("raw_values")
        RecordReview(raw.keys().asSequence().associateWith { raw.getString(it) },keys("required_keys"),keys("seen_keys"))
    } }
    override suspend fun write(recordId:String,review:RecordReview) = withContext(Dispatchers.IO) { mutex.withLock {
        check(root.mkdirs() || root.isDirectory)
        val json=JSONObject().put("raw_values",JSONObject(review.rawValues))
            .put("required_keys",JSONArray(review.requiredKeys.sorted())).put("seen_keys",JSONArray(review.seenKeys.sorted()))
        val target=file(recordId);val output=target.startWrite()
        try { output.write(json.toString().toByteArray());target.finishWrite(output) }
        catch(error:Throwable) { target.failWrite(output);throw error }
    } }
    override suspend fun remove(recordId:String) = withContext(Dispatchers.IO) { mutex.withLock { file(recordId).delete() } }
}
