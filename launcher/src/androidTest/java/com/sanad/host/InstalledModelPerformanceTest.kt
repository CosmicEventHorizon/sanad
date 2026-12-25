package com.sanad.host

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import ai.onnxruntime.TensorInfo
import ai.onnxruntime.providers.NNAPIFlags
import androidx.test.platform.app.InstrumentationRegistry
import com.sanad.runtime.OtaAssets
import android.os.Debug
import android.os.SystemClock
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Test
import java.nio.FloatBuffer
import java.util.EnumSet
import kotlin.math.abs

/** Measure kernel choices against already downloaded weights; no app/model replacement. */
class InstalledModelPerformanceTest {
    @Test fun compareExecutionOptions() {
        val instrumentation=InstrumentationRegistry.getInstrumentation();val context=instrumentation.targetContext
        val environment=OrtEnvironment.getEnvironment();val results=JSONArray()
        val ctcOnly=InstrumentationRegistry.getArguments().getString("model")=="ctc"
        for(path in listOf("forms/Pregnancy/dayone_anchors.onnx","models/ppocrv5_latin/recognizer.onnx").filter { !ctcOnly || it.startsWith("models/") }) {
            val file=checkNotNull(OtaAssets(context).file(path))
            var baseline: FloatArray?=null
            for(profile in listOf("basic2","all2","all4","nnapi_fp16")) {
                val row=JSONObject().put("model",path).put("profile",profile)
                try {
                    val began=SystemClock.elapsedRealtime()
                    val options=OrtSession.SessionOptions().apply {
                        setIntraOpNumThreads(if(profile=="all4")4 else 2);setInterOpNumThreads(1)
                        setExecutionMode(OrtSession.SessionOptions.ExecutionMode.SEQUENTIAL)
                        setOptimizationLevel(if(profile=="basic2")OrtSession.SessionOptions.OptLevel.BASIC_OPT else OrtSession.SessionOptions.OptLevel.ALL_OPT)
                        setCPUArenaAllocator(false);setMemoryPatternOptimization(false)
                        if(profile=="nnapi_fp16")addNnapi(EnumSet.of(NNAPIFlags.USE_FP16))
                    }
                    options.use {
                        environment.createSession(file.absolutePath,options).use { session->
                            row.put("load_ms",SystemClock.elapsedRealtime()-began)
                            val shape=(session.inputInfo.values.first().info as TensorInfo).shape.copyOf()
                            if(path.startsWith("models/")) {
                                val configFile=checkNotNull(OtaAssets(context).file("models/ppocrv5_latin/input_configuration.json"))
                                val config=JSONObject(configFile.readText())
                                shape[0]=1;shape[1]=3;shape[2]=config.optLong("height",48);shape[3]=config.optLong("width",640)
                            }
                            require(shape.all { it>0 })
                            val count=shape.fold(1L) { a,b->a*b }.toInt()
                            val pixels=FloatArray(count) { .5f }
                            OnnxTensor.createTensor(environment,FloatBuffer.wrap(pixels),shape).use { input->
                                val times=JSONArray()
                                repeat(4) { iteration->
                                    val tick=SystemClock.elapsedRealtime()
                                    session.run(mapOf(session.inputNames.first() to input)).use { output->
                                        val elapsed=SystemClock.elapsedRealtime()-tick
                                        times.put(elapsed)
                                        if(iteration==3) {
                                            val values=(output[0] as OnnxTensor).floatBuffer.let { b->FloatArray(b.remaining()).also(b::get) }
                                            if(baseline==null)baseline=values
                                            val reference=baseline!!
                                            row.put("maximum_output_difference",values.indices.maxOf { abs(values[it]-reference[it]).toDouble() })
                                        }
                                    }
                                }
                                row.put("forward_ms",times).put("pss_kib",Debug.getPss())
                            }
                        }
                    }
                }catch(error: Throwable){row.put("error",error.toString())}
                results.put(row)
                instrumentation.sendStatus(0,android.os.Bundle().apply { putString("stream","SANAD_KERNEL_RESULT="+row.toString()+"\n") })
            }
        }
    }
}
