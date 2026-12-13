package com.sanad.runtime

/** Feature calls this only from an idle/home screen, never during camera/OCR work. */
object HostUpdates { var checkWhileIdle: (() -> Unit)? = null }
