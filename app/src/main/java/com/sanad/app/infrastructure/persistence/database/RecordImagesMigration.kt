package com.sanad.app.infrastructure.persistence.database

import android.content.Context
import androidx.room.migration.Migration
import androidx.sqlite.db.SupportSQLiteDatabase
import com.sanad.app.infrastructure.persistence.images.AndroidRecordImageStore
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import java.io.File

/** Rebuild all tables so FK actions match the supplied PostgreSQL contract, without cascading away data. */
class RecordImagesMigration(private val context: Context): Migration(3,4) {
    override fun migrate(db: SupportSQLiteDatabase) {
        val originalDeferral=db.query("PRAGMA defer_foreign_keys").use { it.moveToFirst();it.getInt(0) }
        db.execSQL("PRAGMA defer_foreign_keys = ON")
        val names=SchemaSql.tableNames
        val counts=names.associateWith { name -> db.query("SELECT COUNT(*) FROM `$name`").use { it.moveToFirst();it.getLong(0) } }
        for(statement in SchemaSql.statements.filter { it.startsWith("CREATE TABLE") }) {
            val table=Regex("CREATE TABLE IF NOT EXISTS `([^`]+)`").find(statement)!!.groupValues[1]
            // FK targets deliberately keep their final names. Android SQLite versions
            // do not all rewrite FK names identically during ALTER TABLE RENAME.
            db.execSQL(statement.replaceFirst("`$table`","`_schema4_$table`"))
        }
        val temporaryIndexes=SchemaSql.statements.filter { it.startsWith("CREATE") && !it.startsWith("CREATE TABLE") }.map { statement ->
            var temporary=statement.replace("`index_","`_schema4_index_")
            for(name in names)temporary=temporary.replace("`$name`","`_schema4_$name`")
            db.execSQL(temporary)
            Regex("`(_schema4_index_[^`]+)`").find(temporary)!!.groupValues[1]
        }
        for(name in names) {
            val columns=db.query("PRAGMA table_info(`$name`)").use { cursor -> buildList { while(cursor.moveToNext())add(cursor.getString(cursor.getColumnIndexOrThrow("name"))) } }
            val selected=columns.joinToString(",") { "`$it`" }
            db.execSQL("INSERT INTO `_schema4_$name` ($selected) SELECT $selected FROM `$name`")
            check(counts.getValue(name)==db.query("SELECT COUNT(*) FROM `_schema4_$name`").use { it.moveToFirst();it.getLong(0) }) { "Migration row count differs for $name" }
        }
        // Children first. New FK actions are NO ACTION and deferred until all final table names exist.
        for(name in names.asReversed())db.execSQL("DROP TABLE `$name`")
        for(name in names)db.execSQL("ALTER TABLE `_schema4_$name` RENAME TO `$name`")
        SchemaSql.statements.filter { !it.startsWith("CREATE TABLE") }.forEach(db::execSQL)
        temporaryIndexes.forEach { db.execSQL("DROP INDEX `$it`") }
        SchemaSql.installChecks(db)
        val violations=db.query("PRAGMA foreign_key_check").use { c -> buildList { while(c.moveToNext())add(c.getString(0)+" -> "+c.getString(2)) } }
        check(violations.isEmpty()) { "Foreign key error after migration: $violations" }
        // Reset transient deferred counters only after checking the complete rebuilt graph.
        db.execSQL("PRAGMA defer_foreign_keys = OFF")
        if(originalDeferral!=0)db.execSQL("PRAGMA defer_foreign_keys = ON")
        // TODO(legacy-images): schema 3 did not retain image URIs. Recover only exact-ID
        // archive matches when the original is still readable; never guess photos by filename/time.
        val images=AndroidRecordImageStore(context)
        File(context.filesDir,"migration-archives").listFiles().orEmpty().filter { it.extension=="json" && !it.name.endsWith("-report.json") }.forEach { archive ->
            val rows=runCatching { JSONObject(archive.readText()).getJSONArray("medical_records") }.getOrNull() ?: return@forEach
            for(i in 0 until rows.length()) {
                val row=rows.getJSONObject(i);val id=row.optString("id");val source=row.optString("sourceImageUri")
                if(source.isBlank() || !db.query("SELECT id FROM `Record` WHERE id = ? AND record_images IS NULL",arrayOf(id)).use { it.moveToFirst() })continue
                val saved=runCatching { runBlocking { images.save(id,listOf(source)) } }.getOrNull() ?: continue
                db.execSQL("UPDATE `Record` SET record_images = ? WHERE id = ?",arrayOf(RecordImagesConverter().encode(saved),id))
            }
        }
    }
}
