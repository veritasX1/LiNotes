import java.util.Properties
import org.gradle.api.artifacts.component.ModuleComponentIdentifier

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("io.github.takahirom.roborazzi")
}

val keystoreProperties = Properties().apply {
    val file = rootProject.file("keystore.properties")
    if (file.exists()) file.inputStream().use { load(it) }
}

android {
    namespace = "io.github.veritasx1.linotes"
    compileSdk = 36

    defaultConfig {
        applicationId = "io.github.veritasx1.linotes"
        minSdk = 26
        targetSdk = 35
        versionCode = 34
        versionName = "2.7"
    }

    signingConfigs {
        create("release") {
            if (keystoreProperties.isNotEmpty()) {
                storeFile = rootProject.file(keystoreProperties["storeFile"] as String)
                storePassword = keystoreProperties["storePassword"] as String
                keyAlias = keystoreProperties["keyAlias"] as String
                keyPassword = keystoreProperties["keyPassword"] as String
            }
        }
    }

    buildTypes {
        release {
            signingConfig = if (keystoreProperties.isNotEmpty()) signingConfigs.getByName("release") else signingConfigs.getByName("debug")
            isMinifyEnabled = false
            manifestPlaceholders["appLabel"] = "LiNotes"
            manifestPlaceholders["testVor"] = ""
        }
        // Testfassung neben der echten App: eigener Paketname, eigene Daten, eigenes Konto
        debug {
            applicationIdSuffix = ".debug"
            versionNameSuffix = "-debug"
            manifestPlaceholders["appLabel"] = "Test LiNotes"
            manifestPlaceholders["testVor"] = "Test: "
        }
    }

    // Karte 68be1961: graues Symbol mit Band „TEST“ (src/testfassung, erzeugt von testfassung.py) für alles, was neben der echten App liegt
    sourceSets.getByName("debug").res.srcDir("src/testfassung/res")

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
    }

    testOptions {
        unitTests.isIncludeAndroidResources = true
        unitTests.all {
            it.systemProperty("robolectric.pixelCopyRenderMode", "hardware")
            // Tests check the German texts (the source language) – regardless of the computer's locale.
            it.systemProperty("linotes.language", (project.findProperty("lang") as String?) ?: "de")
            it.systemProperty("linotes.repo", rootProject.file("..").canonicalPath)
            // What is really in the release package, for LicensesTest (card e54876f5)
            it.jvmArgumentProviders.add(CommandLineArgumentProvider {
                val packed = configurations.getByName("releaseRuntimeClasspath").incoming
                    .artifactView { attributes { attribute(Attribute.of("artifactType", String::class.java), "android-classes-jar") } }
                    .artifacts.artifacts.map { a -> a.id.componentIdentifier }.filterIsInstance<ModuleComponentIdentifier>()
                listOf("-Dlinotes.bestandteile=" + packed.map { c -> "${c.group}:${c.module}:${c.version}" }.distinct().sorted().joinToString(","))
            })
            // ./gradlew testDebugUnitTest --tests '*E2ETest*' --tests '*InteropTest*' -Pinterop=1: writes shared/interop/android*.json anew
            (project.findProperty("interop") as String?)?.let { on -> it.systemProperty("linotes.interop", on) }
            // Homepage/help pictures: ./gradlew testDebugUnitTest --tests '*MarketingShots*' -Pshots=/folder
            (project.findProperty("shots") as String?)?.let { folder -> it.systemProperty("linotes.shots", folder) }
        }
    }

    packaging {
        resources.excludes.add("/META-INF/{AL2.0,LGPL2.1}")
    }
}

// The translations: one catalogue for both apps, kept with the Ubuntu app.
val copyLocale by tasks.registering(Sync::class) {
    from(rootProject.file("../linux/linotes/locale")) { include("*.json") }
    into(layout.buildDirectory.dir("generated/locale/locale"))
}
// Einstellungen › Lizenzen (card e33723b6): the same file as the Ubuntu about dialog.
val copyLicenses by tasks.registering(Sync::class) {
    from(rootProject.file("../shared/lizenzen")) { include("lizenzen.json") }
    into(layout.buildDirectory.dir("generated/licenses/lizenzen"))
}
android.sourceSets["main"].assets.srcDir(layout.buildDirectory.dir("generated/licenses"))
android.sourceSets["main"].assets.srcDir(layout.buildDirectory.dir("generated/locale"))
tasks.named("preBuild") { dependsOn(copyLocale, copyLicenses) }

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.09.03")
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.6")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.6")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.6")
    implementation("androidx.activity:activity-compose:1.9.2")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.1")
    // QR codes (display and scan) without Google services.
    implementation("com.google.zxing:core:3.5.3")
    val cameraxVersion = "1.6.2"
    implementation("androidx.camera:camera-core:$cameraxVersion")
    implementation("androidx.camera:camera-camera2:$cameraxVersion")
    implementation("androidx.camera:camera-lifecycle:$cameraxVersion")
    implementation("androidx.camera:camera-view:$cameraxVersion")
    // Fingerprint / face / device PIN for locked notes.
    implementation("androidx.biometric:biometric:1.1.0")
    implementation("androidx.fragment:fragment-ktx:1.8.3")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.13")
    testImplementation("io.github.takahirom.roborazzi:roborazzi:1.32.2")
    testImplementation("io.github.takahirom.roborazzi:roborazzi-compose:1.32.2")
    testImplementation("androidx.compose.ui:ui-test-junit4")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}

// Kotlin like Java on 17, whatever JDK runs Gradle (the M1 has only JDK 21).
kotlin {
    compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) }
}
