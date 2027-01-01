import java.util.Properties

plugins {
    id("com.android.application")
}

// 签名证书和密码放在 coin-flip/keys，不写进代码。没有该文件时 release 包用本机调试证书。
val keystoreProps = Properties().apply {
    val file = rootProject.file("../keys/keystore.properties")
    if (file.exists()) file.inputStream().use(::load)
}

android {
    namespace = "com.coinflip.app"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.coinflip.app"
        minSdk = 26
        targetSdk = 36
        versionCode = 5
        versionName = "1.4.0"
        // 只给真机测试用：加 -PwebDebug=true 时允许电脑经 USB 检查页面。正式包是 false。
        buildConfigField("boolean", "WEB_DEBUG", providers.gradleProperty("webDebug").getOrElse("false"))
    }

    signingConfigs {
        if (keystoreProps.containsKey("storeFile")) {
            create("release") {
                storeFile = rootProject.file("../keys/" + keystoreProps.getProperty("storeFile"))
                storePassword = keystoreProps.getProperty("storePassword")
                keyAlias = keystoreProps.getProperty("keyAlias")
                keyPassword = keystoreProps.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            // 没有正式证书时用本机调试证书，自用可直接安装
            signingConfig = signingConfigs.findByName("release") ?: signingConfigs.getByName("debug")
        }
    }

    buildFeatures {
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    sourceSets {
        // 网页构建产物直接作为 assets 打进安装包
        getByName("main").assets.directories.add("../../web/dist")
    }
}

dependencies {
    implementation("androidx.webkit:webkit:1.14.0")
}
