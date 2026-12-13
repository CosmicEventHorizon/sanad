package com.sanad.app.infrastructure.ocr.dayone;

import android.content.Context;
import ai.onnxruntime.*;
import com.sanad.app.infrastructure.ocr.AssetOnnxSessionLoader;
import org.json.JSONObject;
import java.io.*;
import java.nio.charset.StandardCharsets;

/** Adapter from the original frozen mobile reader to Sanad's model loader. */
public final class OnDeviceModels {
    public final OrtEnvironment environment;
    private final Context context;
    private final AssetOnnxSessionLoader loader;
    public OnDeviceModels(Context context, OrtEnvironment environment) {
        this.context=context; this.environment=environment;
        loader=new AssetOnnxSessionLoader(context,environment);
    }
    public JSONObject json(String path) throws Exception {
        try(InputStream input=new com.sanad.runtime.OtaAssets(context).open("models/dayone/"+path);ByteArrayOutputStream output=new ByteArrayOutputStream()) {
            byte[] buffer=new byte[8192];int count;
            while((count=input.read(buffer))!=-1)output.write(buffer,0,count);
            return new JSONObject(output.toString(StandardCharsets.UTF_8.name()));
        }
    }
    public OrtSession open(String path) throws Exception {
        return loader.load("models/dayone/"+path);
    }
}
