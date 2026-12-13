package com.sanad.runtime

import kotlinx.coroutines.sync.Mutex

/** Survives Activity recreation; only one updater may write partial files/activate. */
object OtaCoordinator { val mutex = Mutex() }
