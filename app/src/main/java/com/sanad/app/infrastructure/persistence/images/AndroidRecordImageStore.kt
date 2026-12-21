package com.sanad.app.infrastructure.persistence.images

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.net.Uri
import androidx.exifinterface.media.ExifInterface
import com.sanad.app.domain.service.IRecordImageStore
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.withContext
import java.io.File
import java.io.FileOutputStream
import java.security.MessageDigest
import java.util.UUID

/** Originals stay in app-private files, independent of temporary camera/gallery grants.
 * References are portable object keys, suitable for the private sanad-scans bucket.
 * TODO(sync-scans): upload through an authenticated storage adapter when backend configuration exists.
 */
class AndroidRecordImageStore(private val context: Context): IRecordImageStore {
    private val root get() = File(context.filesDir,"scans")
    override suspend fun save(recordId: String, sourceUris: List<String>): List<String> = withContext(Dispatchers.IO) {
        val saved=mutableListOf<String>()
        try {
            val directory=MessageDigest.getInstance("SHA-256").digest(recordId.toByteArray()).joinToString("") { "%02x".format(it) }
            for(source in sourceUris) {
                val folder=File(root,directory).apply { check(mkdirs() || isDirectory) { "Cannot create scan storage" } }
                val temporary=File(folder,UUID.randomUUID().toString()+".part")
                try {
                    val uri=Uri.parse(source)
                    val input=if(uri.scheme.isNullOrBlank()) File(source).inputStream() else context.contentResolver.openInputStream(uri) ?: error("Cannot read scanned image")
                    input.use { stream -> FileOutputStream(temporary).use { output -> stream.copyTo(output);output.fd.sync() } }
                    val bounds=BitmapFactory.Options().apply { inJustDecodeBounds=true };BitmapFactory.decodeFile(temporary.path,bounds)
                    check(bounds.outWidth>0 && bounds.outHeight>0) { "Scanned image could not be saved as a readable image" }
                    val extension=when(bounds.outMimeType) { "image/png" -> "png";"image/webp" -> "webp";"image/heif","image/heic" -> "heic";"image/gif" -> "gif";"image/bmp" -> "bmp";else -> "jpg" }
                    val target=File(folder,UUID.randomUUID().toString()+"."+extension)
                    check(temporary.renameTo(target)) { "Cannot finish saving the scanned image" }
                    saved.add(target.relativeTo(context.filesDir).invariantSeparatorsPath)
                } finally { temporary.delete() }
            }
            saved.toList()
        } catch(failure: Exception) {
            withContext(NonCancellable) { remove(saved) };throw failure
        }
    }
    fun resolve(reference: String): File? {
        if(!reference.startsWith("scans/"))return null
        val file=File(context.filesDir,reference).canonicalFile
        return file.takeIf { it.toPath().startsWith(root.canonicalFile.toPath()) && it.isFile }
    }
    override suspend fun remove(references: List<String>) = withContext(Dispatchers.IO) {
        references.forEach { reference -> resolve(reference)?.let { file -> file.delete();file.parentFile?.takeIf { it.listFiles().isNullOrEmpty() }?.delete() } }
    }
    fun preview(reference: String, maxSide: Int): Bitmap? {
        val file=resolve(reference) ?: return null
        val bounds=BitmapFactory.Options().apply { inJustDecodeBounds=true };BitmapFactory.decodeFile(file.path,bounds)
        var sample=1;while(maxOf(bounds.outWidth,bounds.outHeight)/sample>maxSide)sample*=2
        val bitmap=BitmapFactory.decodeFile(file.path,BitmapFactory.Options().apply { inSampleSize=sample }) ?: return null
        val orientation=ExifInterface(file).getAttributeInt(ExifInterface.TAG_ORIENTATION,ExifInterface.ORIENTATION_NORMAL)
        val matrix=Matrix()
        when(orientation) {
            ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> matrix.setScale(-1f,1f)
            ExifInterface.ORIENTATION_ROTATE_180 -> matrix.setRotate(180f)
            ExifInterface.ORIENTATION_FLIP_VERTICAL -> matrix.setScale(1f,-1f)
            ExifInterface.ORIENTATION_TRANSPOSE -> { matrix.setRotate(90f);matrix.postScale(-1f,1f) }
            ExifInterface.ORIENTATION_ROTATE_90 -> matrix.setRotate(90f)
            ExifInterface.ORIENTATION_TRANSVERSE -> { matrix.setRotate(270f);matrix.postScale(-1f,1f) }
            ExifInterface.ORIENTATION_ROTATE_270 -> matrix.setRotate(270f)
        }
        if(matrix.isIdentity)return bitmap
        return Bitmap.createBitmap(bitmap,0,0,bitmap.width,bitmap.height,matrix,true).also { if(it!==bitmap)bitmap.recycle() }
    }
}
