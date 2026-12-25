package com.sanad.host

import android.content.Context
import android.content.ContextWrapper
import com.sanad.runtime.*
import java.io.File
import java.net.URI
import java.net.URL
import java.nio.file.Files
import java.security.KeyStore
import java.security.MessageDigest
import java.security.cert.X509Certificate
import javax.net.ssl.*

/** Test-only pinned HTTPS channel and isolated store. Never changes the installed channel. */
internal object CandidateOtaValidation {
    fun prepare(host: Context,base: String,pin: String, isolatedData: Boolean = false): Pair<Context,OtaStore> {
        require(base=="https://localhost:8766")
        require(Regex("[0-9a-f]{64}").matches(pin))
        val trust=object: X509TrustManager {
            override fun getAcceptedIssuers()=emptyArray<X509Certificate>()
            override fun checkClientTrusted(chain: Array<X509Certificate>,authType: String)=error("Client certificates unsupported")
            override fun checkServerTrusted(chain: Array<X509Certificate>,authType: String) {
                require(chain.isNotEmpty())
                chain[0].checkValidity()
                val digest=MessageDigest.getInstance("SHA-256").digest(chain[0].encoded).joinToString(""){"%02x".format(it)}
                require(digest==pin){"Candidate certificate pin differs"}
            }
        }
        val ssl=SSLContext.getInstance("TLS").apply { init(null,arrayOf(trust),null) }
        fun connection(url: String)=(URL(url).openConnection() as HttpsURLConnection).apply {
            sslSocketFactory=ssl.socketFactory;connectTimeout=20000;readTimeout=60000
        }
        val root=File(host.filesDir,"pipeline-validation").apply { mkdirs() }
        val namespace="candidate-ui-"+java.util.UUID.randomUUID().toString()
        val context=object: ContextWrapper(host) {
            override fun getFilesDir()=root
            override fun getCacheDir()=File(root,"cache").apply { mkdirs() }
            override fun getCodeCacheDir()=File(root,"code-cache").apply { mkdirs() }
            override fun getApplicationContext(): Context=this
            override fun getDatabasePath(name: String): File = if(isolatedData)
                File(root,"databases/$namespace/$name").apply { parentFile!!.mkdirs() } else super.getDatabasePath(name)
            override fun getSharedPreferences(name: String, mode: Int) =
                super.getSharedPreferences(if(isolatedData)"$namespace-$name" else name,mode)
        }
        val store=OtaStore(File(root,"ota"));val installed=OtaStore(File(host.filesDir,"ota"))
        // Same filesystem/UID: unchanged weights need neither copying nor downloading.
        for(item in checkNotNull(installed.active()).files) {
            if(!installed.complete(item) || store.file(item).exists())continue
            // Some Android filesystems disallow hard links to sealed APK/model
            // objects. A private same-UID symlink reuses the original read-only file.
            Files.createSymbolicLink(store.file(item).toPath(),installed.file(item).toPath())
            OtaStore.atomicWrite(File(store.objects,item.objectName+".verified"),item.sha256)
        }
        val drive=object: DriveTransport() {
            override fun manifest(): String {
                val c=connection("$base/manifest.json")
                try { require(c.responseCode==200);return c.inputStream.bufferedReader().use { it.readText() } }
                finally { c.disconnect() }
            }
            override fun connect(uri: URI): java.net.HttpURLConnection {
                val id=uri.rawQuery.orEmpty().split('&').single { it.startsWith("id=") }.substringAfter('=')
                require(Regex("[0-9a-f]{64}").matches(id))
                return connection("$base/$id")
            }
        }
        val manifest=OtaUpdater(store,drive).prepareDetailed { android.util.Log.i("SanadCandidateOTA",it.display) }
        store.activate(manifest)
        return context to store
    }
}
