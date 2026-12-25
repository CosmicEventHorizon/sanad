package com.sanad.app.domain.service

/** Readings that cannot fit a typed column stay available without blocking save. */
data class RecordReview(
    val rawValues: Map<String,String> = emptyMap(),
    val requiredKeys: Set<String> = emptySet(),
    val seenKeys: Set<String> = emptySet(),
) {
    val reviewed get() = seenKeys.containsAll(requiredKeys)
}

interface IRecordReviewStore {
    suspend fun read(recordId:String): RecordReview?
    suspend fun write(recordId:String,review:RecordReview)
    suspend fun remove(recordId:String)
}

class MemoryRecordReviewStore: IRecordReviewStore {
    private val rows=mutableMapOf<String,RecordReview>()
    override suspend fun read(recordId:String)=rows[recordId]
    override suspend fun write(recordId:String,review:RecordReview) { rows[recordId]=review }
    override suspend fun remove(recordId:String) { rows.remove(recordId) }
}
