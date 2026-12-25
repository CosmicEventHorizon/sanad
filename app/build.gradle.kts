plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.kapt")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "com.sanad.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.sanad.app"
        minSdk = 26
        targetSdk = 35
        versionCode = 16
        versionName = "1.12.1"
        testInstrumentationRunner = "com.sanad.app.OtaTestRunner"
        vectorDrawables.useSupportLibrary = true
    }

    buildFeatures { compose = true }
    providers.gradleProperty("sanadTestAbi").orNull?.let { testAbi ->
        buildTypes.getByName("debug").ndk { abiFilters += testAbi }
    }
    sourceSets.getByName("main").assets.setSrcDirs(emptyList<String>())
    androidResources {
        noCompress += "onnx"
        additionalParameters += listOf("--stable-ids", rootProject.file("launcher/build/intermediates/stable_resource_ids_file/release/processReleaseResources/stableIds.txt").absolutePath)
    }
    packaging.resources.excludes += "/META-INF/{AL2.0,LGPL2.1}"
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    implementation(project(":runtime"))
    val composeBom = platform("androidx.compose:compose-bom:2024.11.00")
    implementation(composeBom)
    androidTestImplementation(composeBom)
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.activity:activity-compose:1.10.0")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.navigation:navigation-compose:2.8.5")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")

    implementation("androidx.room:room-runtime:2.6.1")
    implementation("androidx.room:room-ktx:2.6.1")
    kapt("androidx.room:room-compiler:2.6.1")

    implementation("androidx.camera:camera-core:1.4.1")
    implementation("androidx.camera:camera-camera2:1.4.1")
    implementation("androidx.camera:camera-lifecycle:1.4.1")
    implementation("androidx.camera:camera-view:1.4.1")
    implementation("androidx.exifinterface:exifinterface:1.3.7")
    implementation("org.opencv:opencv:4.13.0")
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.20.0")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
    testImplementation("org.jetbrains.kotlinx:kotlinx-coroutines-test:1.9.0")
    androidTestImplementation("androidx.test.ext:junit:1.2.1")
    androidTestImplementation("androidx.test.espresso:espresso-core:3.6.1")
    androidTestImplementation("androidx.compose.ui:ui-test-junit4")
    debugImplementation("androidx.compose.ui:ui-tooling")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}

kapt { correctErrorTypes = true; arguments { arg("room.schemaLocation", "$projectDir/schemas") } }


// Shared AndroidX code in the host must see the same resource IDs in the feature APK.
tasks.matching { it.name == "processDebugResources" || it.name == "processReleaseResources" }.configureEach {
    dependsOn(":launcher:processReleaseResources")
    inputs.file(rootProject.file("launcher/build/intermediates/stable_resource_ids_file/release/processReleaseResources/stableIds.txt"))
}
