package com.sanad.host

import android.content.Context
import android.net.Uri
import android.os.SystemClock
import androidx.test.platform.app.InstrumentationRegistry
import com.sanad.runtime.OtaStore
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Test
import java.io.File
import kotlin.coroutines.Continuation
import kotlin.coroutines.intrinsics.COROUTINE_SUSPENDED
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException
import kotlin.coroutines.suspendCoroutine

/** Benchmarks the feature/models ALREADY installed by OTA, without reseeding them. */
class InstalledFeaturePipelineTest {
    @Test fun auditIsolatedMarks() {
        val i=InstrumentationRegistry.getInstrumentation()
        val host=i.targetContext
        val context=object:android.content.ContextWrapper(host) {
            override fun getFilesDir()=File(host.filesDir,"pipeline-validation")
            override fun getCacheDir()=File(host.filesDir,"pipeline-validation/cache")
        }
        val store=OtaStore(File(host.filesDir,"pipeline-validation/ota"))
        val loaded=FeatureLoader(context,store).load(checkNotNull(store.active()))
        org.opencv.android.OpenCVLoader.initLocal()
        val type=loaded.context.classLoader.loadClass("com.sanad.app.infrastructure.ocr.HandwrittenMarkReader")
        val reader=type.getField("INSTANCE").get(null)
        val method=type.getMethod("recognize",android.graphics.Bitmap::class.java)
        val report=JSONObject()
        File(context.cacheDir,"diagnostics").walkTopDown().filter { it.isFile && it.parentFile?.name=="ocr" && it.extension=="png" }.forEach { file->
            val bitmap=android.graphics.BitmapFactory.decodeFile(file.absolutePath)
            val mark=try { method.invoke(reader,bitmap) } finally { bitmap.recycle() }
            if(mark!=null)report.put(file.relativeTo(File(context.cacheDir,"diagnostics")).path,
                mark.javaClass.getMethod("getText").invoke(mark))
        }
        i.sendStatus(0,android.os.Bundle().apply { putString("stream","SANAD_MARK_AUDIT="+report.toString()+"\n") })
    }
    @Test fun inventoryStoredRecords() {
        val i=InstrumentationRegistry.getInstrumentation();val file=i.targetContext.getDatabasePath("sanad.db")
        val report=JSONObject().put("database_exists",file.isFile)
        if(file.isFile)android.database.sqlite.SQLiteDatabase.openDatabase(file.absolutePath,null,
            android.database.sqlite.SQLiteDatabase.OPEN_READONLY).use { database->
            val tables=listOf("Patient","Record","RecordDetails","MotherHistory","MotherHistoryPregnancyAnomaly",
                "MotherHistoryDelivery","Pregnancy","PregnancyVisit","Delivery","MotherEarlyPP","NeonateEarlyPN","MotherLatePP","NeonateLatePN")
            for(table in tables) {
                val hash=java.security.MessageDigest.getInstance("SHA-256");var count=0
                database.rawQuery("SELECT * FROM \"$table\" ORDER BY id",null).use { cursor->
                    while(cursor.moveToNext()) {
                        count++
                        for(column in 0 until cursor.columnCount) {
                            if(InstrumentationRegistry.getArguments().getString("ignore_record_data")=="true" && cursor.getColumnName(column)=="record_data")continue
                            val value=if(cursor.isNull(column))JSONObject.NULL else cursor.getString(column)
                            hash.update(JSONArray().put(cursor.getType(column)).put(value).toString().toByteArray(Charsets.UTF_8))
                        }
                    }
                }
                report.put(table,JSONObject().put("rows",count).put("content_sha256",hash.digest().joinToString(""){"%02x".format(it)}))
            }
        }
        i.sendStatus(0,android.os.Bundle().apply { putString("stream","SANAD_RECORD_INVENTORY="+report.toString()+"\n") })
    }
    @Test fun removeIsolatedValidationArtifacts() {
        val args=InstrumentationRegistry.getArguments();val expected=args.getString("publish_release")
        org.junit.Assume.assumeTrue("Explicit post-publication cleanup only",expected!=null)
        val host=InstrumentationRegistry.getInstrumentation().targetContext
        require(OtaStore(File(host.filesDir,"ota")).active()?.release==expected)
        require(File(host.filesDir,"pipeline-validation").deleteRecursively())
        File(host.getExternalFilesDir(null),"pipeline-diagnostics.zip").delete()
    }
    @Test fun exportPipelineDiagnostics() {
        val i=InstrumentationRegistry.getInstrumentation();val host=i.targetContext
        val root=File(host.filesDir,"pipeline-validation/cache/diagnostics")
        require(root.isDirectory)
        val destination=File(host.getExternalFilesDir(null),"pipeline-diagnostics.zip")
        java.util.zip.ZipOutputStream(destination.outputStream().buffered()).use { zip->
            root.walkTopDown().filter(File::isFile).forEach { file->
                zip.putNextEntry(java.util.zip.ZipEntry(file.relativeTo(root).invariantSeparatorsPath))
                file.inputStream().use { it.copyTo(zip) };zip.closeEntry()
            }
        }
        i.sendStatus(0,android.os.Bundle().apply { putString("stream","SANAD_DIAGNOSTICS="+destination.absolutePath+"\n") })
    }
    @Test fun activatePublishedUpdateFromValidatedCache() {
        val args=InstrumentationRegistry.getArguments();val expected=args.getString("publish_release")
        org.junit.Assume.assumeTrue("Explicit release activation only",expected!=null)
        val i=InstrumentationRegistry.getInstrumentation();val host=i.targetContext
        val candidate=OtaStore(File(host.filesDir,"pipeline-validation/ota"))
        val installed=OtaStore(File(host.filesDir,"ota"))
        val manifest=com.sanad.runtime.OtaManifest.parse(com.sanad.runtime.DriveTransport().manifest())
        require(manifest.release==expected){"Drive release differs from the explicitly validated target"}
        var reused=0L
        for(item in manifest.files) {
            if(installed.complete(item))continue
            require(candidate.complete(item) && candidate.verify(item,candidate.file(item))){"Published asset was not validated on this phone: ${item.path}"}
            val source=candidate.file(item)
            require(!java.nio.file.Files.isSymbolicLink(source.toPath())){"Missing original installed object: ${item.path}"}
            // Move existing verified bytes on this phone; never transfer models twice.
            installed.seal(item,source)
            java.nio.file.Files.createSymbolicLink(source.toPath(),installed.file(item).toPath())
            reused+=item.bytes
        }
        val transport=object:com.sanad.runtime.DriveTransport(){ override fun manifest()=manifest.json }
        val prepared=com.sanad.runtime.OtaUpdater(installed,transport).prepareDetailed { }
        installed.activate(prepared)
        try { FeatureLoader(host,installed).load(prepared);installed.healthy() }
        catch(error:Throwable){installed.reject(prepared);throw error}
        i.sendStatus(0,android.os.Bundle().apply { putString("stream","SANAD_PUBLISHED_UPDATE="+JSONObject().put("release",prepared.release).put("bytes_reused_from_validation",reused).put("apk_reinstalled",false).toString()+"\n") })
    }
    @Test fun inventoryStoredScanImages() {
        val i=InstrumentationRegistry.getInstrumentation();val root=i.targetContext.filesDir
        val images=JSONArray()
        root.walkTopDown().onEnter { it.name !in setOf("ota","pipeline-validation") }.filter { it.isFile && it.extension.lowercase() in setOf("jpg","jpeg","png") }.forEach { file->
            val options=android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds=true }
            android.graphics.BitmapFactory.decodeFile(file.absolutePath,options)
            images.put(JSONObject().put("path",file.absolutePath).put("bytes",file.length()).put("width",options.outWidth).put("height",options.outHeight).put("sha256",OtaStore.sha256(file)))
        }
        i.sendStatus(0,android.os.Bundle().apply { putString("stream","SANAD_STORED_IMAGES="+images.toString()+"\n") })
    }
    private suspend fun invoke(target: Any, name: String, vararg arguments: Any): Any? = suspendCoroutine { continuation ->
        try {
            val method=target.javaClass.methods.single { it.name==name && it.parameterCount==arguments.size+1 }
            val result=method.invoke(target,*arguments,continuation)
            if(result!==COROUTINE_SUSPENDED) continuation.resume(result)
        } catch(error: Throwable) { continuation.resumeWithException(error.cause ?: error) }
    }

    @Test fun benchmarkInstalledFeature() = runBlocking {
        val instrumentation=InstrumentationRegistry.getInstrumentation()
        val args=InstrumentationRegistry.getArguments()
        val candidate=args.getString("candidate")
        val (context,store)=if(candidate!=null)CandidateOtaValidation.prepare(instrumentation.targetContext,candidate,checkNotNull(args.getString("certificate_sha256")))
            else instrumentation.targetContext.let { it to OtaStore(File(it.filesDir,"ota")) }
        val active=checkNotNull(store.active()) { "No installed OTA release" }
        val loaded=FeatureLoader(context,store).load(active)
        val camera=args.getString("camera")=="true"
        val rotation=args.getString("rotation_degrees")?.toInt() ?: 0
        require(rotation in setOf(0,90,180,270))
        val wanted=args.getString("forms")?.split(',')?.toSet()
        val originals=listOf(
            Triple("Pregnancy","/sdcard/Download/IMG_20261222_133702_665.jpg","camera"),
            Triple("MotherHistory","/sdcard/Download/IMG_20261222_133715_175.jpg","camera"),
        )
        val samples=if(camera) originals+(if(args.getString("all_camera")=="true")active.files.filter { it.path.startsWith("config/evaluation/") }.map {
            Triple(File(it.path).nameWithoutExtension,store.file(it).absolutePath,"camera_decoded_pixels")
        } else emptyList()) else listOf(
            "RecordDetails" to "01-pregnancy_monitoring.png",
            "MotherHistory" to "02-identification_and_history.png",
            "Pregnancy" to "03-current_pregnancy.png",
            "Delivery" to "04-labor_and_delivery.png",
            "MotherEarlyPP" to "05-early_postpartum_mother.png",
            "NeonateEarlyPN" to "06-early_postnatal_newborn.png",
            "MotherLatePP" to "07-late_postpartum_mother.png",
            "NeonateLatePN" to "08-late_postnatal_newborn.png",
        ).map { Triple(it.first,"/sdcard/Pictures/Sanad-Examples/"+it.second,"reference") }
        val report=JSONObject().put("release",loaded.release).put("device",android.os.Build.MODEL)
        val pages=JSONArray();report.put("pages",pages)
        val diagnosticSuffix=args.getString("diagnostic_suffix").orEmpty()
        require(Regex("[A-Za-z0-9_-]{0,64}").matches(diagnosticSuffix))
        val suffix=(if(rotation==0)"" else "_rotation_$rotation")+(if(diagnosticSuffix.isEmpty())"" else "_$diagnosticSuffix")
        val destination=File(context.filesDir,"installed_feature_"+(if(camera)"camera" else "reference")+suffix+".json")
        fun emit(text: String) {
            instrumentation.sendStatus(0,android.os.Bundle().apply { putString("stream","SANAD_AUDIT_REPORT="+text+"\n") })
        }
        if(args.getString("report_only")=="true") {
            emit(destination.readText());return@runBlocking
        }
        for((expected,path,cohort) in samples) {
            if(wanted!=null && expected !in wanted)continue
            val image=File(context.cacheDir,"pipeline-benchmark-"+File(path).name)
            // Shell reads the existing selected fixture; pixels stay on the phone.
            require(path.none(Char::isWhitespace))
            val input=if(path.startsWith("/sdcard/"))android.os.ParcelFileDescriptor.AutoCloseInputStream(instrumentation.uiAutomation.executeShellCommand("cat "+path)) else File(path).inputStream()
            input.use { stream -> image.outputStream().use { stream.copyTo(it) } }
            check(image.length()>100) { "Missing fixture $path" }
            if(rotation!=0) {
                // Decode through the actual feature's EXIF/sampling path, then
                // generate the rotation locally. Never transfer another photo.
                val type=loaded.context.classLoader.loadClass("com.sanad.app.infrastructure.ocr.OnDeviceFormProcessingService")
                val decoder=type.getConstructor(Context::class.java).newInstance(loaded.context)
                val method=type.getDeclaredMethod("openBitmap",String::class.java).apply { isAccessible=true }
                val pixels=try { method.invoke(decoder,Uri.fromFile(image).toString()) as android.graphics.Bitmap }
                    finally { (decoder as AutoCloseable).close() }
                val matrix=android.graphics.Matrix().apply { postRotate(rotation.toFloat()) }
                val rotated=android.graphics.Bitmap.createBitmap(pixels,0,0,pixels.width,pixels.height,matrix,true)
                try { image.outputStream().use { rotated.compress(android.graphics.Bitmap.CompressFormat.PNG,100,it) } }
                finally { if(rotated!==pixels)rotated.recycle();pixels.recycle() }
            }
            val sampling=java.util.concurrent.atomic.AtomicBoolean(args.getString("sample_memory")=="true")
            val peakPss=java.util.concurrent.atomic.AtomicInteger(0)
            val sampler=if(sampling.get())kotlin.concurrent.thread(name="sanad-test-memory") {
                while(sampling.get()) {
                    val info=android.os.Debug.MemoryInfo();android.os.Debug.getMemoryInfo(info)
                    peakPss.accumulateAndGet(info.totalPss,::maxOf)
                    Thread.sleep(500)
                }
            } else null
            val uri=Uri.fromFile(image).toString();val began=SystemClock.elapsedRealtime()
            val classifier=loaded.context.classLoader.loadClass("com.sanad.app.infrastructure.ocr.OnDeviceFormClassificationService")
                .getConstructor(Context::class.java).newInstance(loaded.context)
            val classificationDiagnostics=if(args.getString("diagnostics")=="true")File(loaded.context.cacheDir,"diagnostics/$expected${suffix}_classification") else null
            classificationDiagnostics?.let { directory->classifier.javaClass.methods.firstOrNull { it.name=="setDiagnosticDirectory" && it.parameterCount==1 }
                ?.invoke(classifier,directory.absolutePath) }
            val form=invoke(classifier,"classify",uri) as String
            val classified=SystemClock.elapsedRealtime()
            val classification=classifier.javaClass.methods.firstOrNull { it.name=="getClassificationDiagnostic" && it.parameterCount==0 }
                ?.let { JSONObject(it.invoke(classifier) as String) }
            if(args.getString("classification_only")=="true") {
                sampling.set(false);sampler?.join(1000)
                pages.put(JSONObject().put("expected_form",expected).put("form",form).put("cohort",cohort)
                    .put("rotation_degrees",rotation).put("classification",classification ?: JSONObject.NULL)
                    .put("classification_ms",classified-began).put("elapsed_ms",classified-began)
                    .put("fields",JSONObject()))
                destination.writeText(report.put("complete",false).toString(2))
                image.delete()
                continue
            }
            val processor=loaded.context.classLoader.loadClass("com.sanad.app.infrastructure.ocr.OnDeviceFormProcessingService")
                .getConstructor(Context::class.java).newInstance(loaded.context)
            val diagnostics=if(args.getString("diagnostics")=="true")File(loaded.context.cacheDir,"diagnostics/$expected$suffix") else null
            if(diagnostics!=null)processor.javaClass.getMethod("setDiagnosticDirectory",String::class.java).invoke(processor,diagnostics.absolutePath)
            val supportsEvidence=processor.javaClass.methods.any { it.name=="processWithEvidence" }
            var pageNeedsReview=false
            val fields=try {
                if(supportsEvidence) {
                    val outcome=checkNotNull(invoke(processor,"processWithEvidence",uri,form))
                    pageNeedsReview=outcome.javaClass.getMethod("getPageAlignmentNeedsReview").invoke(outcome) as Boolean
                    val raw=outcome.javaClass.getMethod("getFields").invoke(outcome) as List<*>
                    val parser=runCatching { loaded.context.classLoader.loadClass("com.sanad.app.infrastructure.ocr.PostReadParser") }.getOrNull()
                    val parsed=parser?.getMethod("fields",String::class.java,List::class.java)
                        ?.invoke(parser.getField("INSTANCE").get(null),form,raw) as? List<*> ?: raw
                    val validation=loaded.context.classLoader.loadClass("com.sanad.app.infrastructure.ocr.FormFieldValidation")
                    validation.getMethod("adjust",String::class.java,List::class.java).invoke(validation.getField("INSTANCE").get(null),form,parsed) as List<*>
                } else invoke(processor,"process",uri,form) as List<*>
            } finally {
                (processor as? AutoCloseable)?.close();sampling.set(false);sampler?.join(1000)
            }
            val elapsed=SystemClock.elapsedRealtime()-began
            val geometry=processor.javaClass.methods.firstOrNull { it.name=="getGeometryDiagnostic" && it.parameterCount==0 }
                ?.let { JSONObject(it.invoke(processor) as String) }
            val values=JSONObject()
            for(field in fields.filterNotNull()) {
                val key=field.javaClass.getMethod("getKey").invoke(field) as String
                val classificationConfidence=classification?.optDouble("confidence",1.0)?.toFloat() ?: 1f
                val cap=if(classification?.optBoolean("needs_review",false)==true)minOf(.5f,classificationConfidence) else classificationConfidence
                val confidence=field.javaClass.getMethod("getConfidence").invoke(field) as Float
                values.put(key,JSONObject().put("value",field.javaClass.getMethod("getValue").invoke(field))
                    .put("raw_value",field.javaClass.methods.firstOrNull { it.name=="getRawValue" }?.invoke(field))
                    .put("confidence",if(supportsEvidence)confidence else minOf(confidence,cap)))
            }
            val review=if(args.getString("review_analysis")=="true") {
                val type=loaded.context.classLoader.loadClass("com.sanad.app.domain.model.ProcessedForm")
                val processed=type.constructors.single { it.parameterCount==5 }.newInstance(form,uri,fields,
                    classification?.optBoolean("needs_review",false)==true,pageNeedsReview)
                val draftType=loaded.context.classLoader.loadClass("com.sanad.app.application.dto.RecordDraft")
                val companion=draftType.getField("Companion").get(null)
                val draft=companion.javaClass.getMethod("from",type).invoke(companion,processed)
                @Suppress("UNCHECKED_CAST")
                val flags=draft.javaClass.getMethod("getLowConfidenceKeys").invoke(draft) as Set<String>
                JSONObject().put("flagged_fields",JSONArray(flags.toList()))
                    .put("form_type_needs_review",draft.javaClass.getMethod("getFormTypeNeedsReview").invoke(draft))
                    .put("page_alignment_needs_review",pageNeedsReview)
            } else JSONObject.NULL
            val cropHashes=JSONObject()
            diagnostics?.let { directory->directory.walkTopDown().filter { it.isFile && it.extension=="png" }
                .forEach { file->cropHashes.put(file.relativeTo(directory).invariantSeparatorsPath,OtaStore.sha256(file)) } }
            classificationDiagnostics?.let { directory->directory.walkTopDown().filter { it.isFile && it.extension=="png" }
                .forEach { file->cropHashes.put("classification/"+file.relativeTo(directory).invariantSeparatorsPath,OtaStore.sha256(file)) } }
            pages.put(JSONObject().put("expected_form",expected).put("form",form).put("cohort",if(rotation==0)cohort else "camera_decoded_rotation")
                .put("rotation_degrees",rotation)
                .put("geometry",geometry ?: JSONObject.NULL)
                .put("classification",classification ?: JSONObject.NULL)
                .put("review",review)
                .put("sampled_peak_process_pss_kib",if(sampler!=null)peakPss.get() else JSONObject.NULL)
                .put("input_crops_sha256",cropHashes)
                .put("classification_ms",classified-began).put("elapsed_ms",elapsed).put("under_30_seconds",elapsed<30000).put("fields",values))
            destination.writeText(report.put("complete",false).toString(2))
            android.util.Log.i("SanadInstalledAudit","$cohort $expected -> $form: $elapsed ms")
            image.delete()
        }
        destination.writeText(report.put("complete",true).toString(2))
        // Transport just the small report through instrumentation output.
        emit(report.toString())
    }
}
