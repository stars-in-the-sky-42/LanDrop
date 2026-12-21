import org.gradle.api.tasks.Sync
import java.util.Properties

plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

val releaseKeystoreFile = rootProject.projectDir.parentFile
    .resolve(".tools/android-keystore/landrop-release.jks")
val releaseSigningFile = rootProject.projectDir.parentFile
    .resolve(".tools/android-keystore/keystore.properties")
val releaseSigning = Properties().apply {
    if (releaseSigningFile.isFile) {
        releaseSigningFile.inputStream().use { load(it) }
    }
}

val appVersion = Regex("^VERSION\\s*=\\s*\"([^\"]+)\"", RegexOption.MULTILINE)
    .find(rootProject.projectDir.parentFile.resolve("server.py").readText())
    ?.groupValues
    ?.get(1)
    ?: "dev"

val pythonForBuild = System.getenv("LANDROP_BUILD_PYTHON")
    ?: rootProject.projectDir.parentFile.resolve(".venv/Scripts/python.exe").absolutePath

android {
    namespace = "com.landrop.host"
    compileSdk = 37
    buildToolsVersion = "37.0.0"

    defaultConfig {
        applicationId = "com.landrop.host"
        minSdk = 29
        targetSdk = 37
        versionCode = 2
        versionName = appVersion

        ndk {
            abiFilters += "arm64-v8a"
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    signingConfigs {
        create("release") {
            if (releaseKeystoreFile.isFile && !releaseSigning.isEmpty) {
                storeFile = releaseKeystoreFile
                storePassword = releaseSigning.getProperty("storePassword")
                keyAlias = releaseSigning.getProperty("keyAlias")
                keyPassword = releaseSigning.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            isShrinkResources = false
            isDebuggable = false
            signingConfig = if (releaseKeystoreFile.isFile && !releaseSigning.isEmpty) {
                signingConfigs.getByName("release")
            } else {
                signingConfigs.getByName("debug")
            }
        }
    }
}

chaquopy {
    defaultConfig {
        version = "3.14"
        buildPython(pythonForBuild)
    }
    sourceSets {
        getByName("main") {
            srcDir(layout.buildDirectory.dir("generated/python"))
        }
    }
}

dependencies {
    implementation("com.google.zxing:core:3.5.3")
}

// Keep the Windows and Android hosts on one copy of the Python server and web UI.
val syncPythonSources = tasks.register<Sync>("syncPythonSources") {
    from(rootProject.projectDir.parentFile.resolve("server.py"))
    from(rootProject.projectDir.parentFile.resolve("web")) {
        into("web")
    }
    into(layout.buildDirectory.dir("generated/python"))
}

tasks.named("preBuild") {
    dependsOn(syncPythonSources)
}

tasks.matching {
    it.name.endsWith("PythonSources") && it.name != syncPythonSources.name
}.configureEach {
    dependsOn(syncPythonSources)
}
