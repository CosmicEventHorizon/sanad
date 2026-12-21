package com.sanad.app.infrastructure.persistence.database

import androidx.room.TypeConverter
import org.json.JSONArray

/** SQLite has no TEXT[] type; keep the PostgreSQL array semantics at the Room boundary. */
class RecordImagesConverter {
    @TypeConverter fun encode(images: List<String>?): String? = images?.let { JSONArray(it).toString() }
    @TypeConverter fun decode(encoded: String?): List<String>? = encoded?.let {
        val values=JSONArray(it)
        List(values.length()) { index -> require(values.get(index) is String) { "Invalid record_images entry" }; values.getString(index) }
    }
}
