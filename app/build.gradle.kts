import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("com.chaquo.python")
}

android {
    namespace = "com.cryptok.choirscanner"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.cryptok.choirscanner"
        minSdk = 24
        targetSdk = 36
        // Play release version: bump both for every Play upload (Android Studio builds use
        // these). -PversionCode/-PversionName override them; CI sets the run number so each
        // Firebase build installs as an update.
        versionCode = ((project.findProperty("versionCode") as String?)
            ?: System.getenv("GITHUB_RUN_NUMBER") ?: "2").toInt()
        versionName = (project.findProperty("versionName") as String?) ?: "0.1.1"
        // Only for on-phone benchmarks (app/src/androidTest), run with adb, never in CI
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        ndk {
            // Phones are arm64; x86_64 is for the emulator.
            abiFilters += listOf("arm64-v8a", "x86_64")
        }
    }

    signingConfigs {
        // A fixed debug key (committed on purpose, it guards nothing) so every CI build
        // installs over the previous one instead of failing with a signature mismatch.
        getByName("debug") {
            storeFile = file("debug.keystore")
            storePassword = "android"
            keyAlias = "androiddebugkey"
            keyPassword = "android"
        }
        // Play upload key. keystore.properties (repo root, never committed) points at a
        // keystore kept outside the repo; tools/release-bundle.ps1 creates both.
        val props = rootProject.file("keystore.properties")
        if (props.exists()) {
            val p = Properties().apply { props.inputStream().use { load(it) } }
            create("upload") {
                storeFile = file(p.getProperty("storeFile"))
                storePassword = p.getProperty("storePassword")
                keyAlias = p.getProperty("keyAlias")
                keyPassword = p.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            signingConfig = signingConfigs.findByName("upload")
            isMinifyEnabled = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    externalNativeBuild {
        cmake {
            path = file("src/main/cpp/CMakeLists.txt")
        }
    }
    packaging {
        resources.excludes += "/META-INF/{AL2.0,LGPL2.1}"
    }
}

chaquopy {
    defaultConfig {
        // Chaquopy has numpy/OpenCV builds for 3.10; homr runs there with choirscan/compat.py.
        version = "3.10"
        pip {
            // 16 KB page-aligned rebuilds of NumPy, OpenCV and FreeType (arm64), see
            // tools/wheels-16kb/README.md. Their higher build number wins over Chaquopy's.
            options("--find-links", rootProject.file("third_party/wheels").absolutePath)
            install("numpy==1.26.2")
            install("opencv-python==4.5.1.48")
            install("pillow==11.0.0")
            install("typing_extensions")
        }
        // homr opens its tokenizer JSON files by path, so it must be extracted to disk.
        extractPackages("homr")
        pyc {
            src = false
        }
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2025.10.00")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.activity:activity-compose:1.11.0")
    implementation("androidx.core:core-ktx:1.17.0")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.9.4")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.9.4")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.2")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-play-services:1.10.2")

    // Camera capture with edge detection and perspective flattening, on device
    implementation("com.google.android.gms:play-services-mlkit-document-scanner:16.0.0")
    // Lyrics: on-device text recognition (model bundled in the APK)
    implementation("com.google.mlkit:text-recognition:16.0.1")
    // homr's neural networks
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.22.0")
    // Asset loader for the clean score page (Verovio in a WebView)
    implementation("androidx.webkit:webkit:1.14.0")

    debugImplementation("androidx.compose.ui:ui-tooling")
    implementation("androidx.compose.ui:ui-tooling-preview")
    testImplementation("junit:junit:4.13.2")
    androidTestImplementation("androidx.test:runner:1.6.2")
    androidTestImplementation("androidx.test.ext:junit:1.2.1")
    testImplementation("org.json:json:20240303")
}
