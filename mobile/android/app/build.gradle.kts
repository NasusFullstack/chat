import java.util.Properties

plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

android {
    namespace = "kr.pdlab.chupchat"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
        // 알림 플러그인(flutter_local_notifications)이 요구한다. 없으면 빌드가
        // "Call requires API level 26" 류로 통째로 멈춘다
        isCoreLibraryDesugaringEnabled = true
    }

    defaultConfig {
        // TODO: Specify your own unique Application ID (https://developer.android.com/studio/build/application-id.html).
        applicationId = "kr.pdlab.chupchat"
        // You can update the following values to match your application needs.
        // For more information, see: https://flutter.dev/to/review-gradle-config.
        minSdk = flutter.minSdkVersion
        targetSdk = flutter.targetSdkVersion
        // Uses the version code from pubspec.yaml. When using split APKs, 1000 * ABI_VERSION
        // is added automatically by Flutter. (https://developer.android.com/studio/build/configure-apk-splits#configure-APK-versions)
        // You can force using the value of versionCode by specifying the `-P force-version-code-ignoring-abi=true`
        // flag during build.
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    // 서명 정보는 저장소에 안 넣는다. 로컬에서는 key.properties(gitignore 됨),
    // CI에서는 GitHub 비밀값이 만들어 준 같은 파일을 읽는다.
    //
    // **왜 반드시 같은 키여야 하나**: 안드로이드는 앱의 신원을 '패키지 이름 + 서명 키'로
    // 본다. 키가 달라지면 덮어쓰기 설치가 거부되고 사람이 지웠다 다시 깔아야 한다
    // (그때 설정과 로그인 정보가 날아간다). 그래서 어느 컴퓨터에서 빌드하든 같은 키를 쓴다.
    val keyProps = Properties()
    val keyPropsFile = rootProject.file("key.properties")
    if (keyPropsFile.exists()) {
        keyPropsFile.inputStream().use { keyProps.load(it) }
    }

    signingConfigs {
        create("release") {
            if (keyPropsFile.exists()) {
                storeFile = rootProject.file(keyProps.getProperty("storeFile"))
                storePassword = keyProps.getProperty("storePassword")
                keyAlias = keyProps.getProperty("keyAlias")
                keyPassword = keyProps.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            // **키가 없으면 디버그 키로 몰래 떨어지지 않는다**(A-015 8번, A38). 예전엔 CI 에서
            // 비밀값이 빠져도 디버그 키로 서명된 APK 가 그대로 나갈 수 있었다 - 그 APK 는
            // 덮어쓰기 설치가 안 된다(도장이 달라서). 이제 키가 없으면 release 빌드가
            // "SigningConfig release is missing storeFile" 로 멈춘다.
            // 키 없이 release 를 돌려 보고 싶으면 일부러 켠다(배포 금지):
            //   flutter build apk --release -P chupchatDebugSign=true
            // 값이 정확히 true 일 때만이다 - 예전엔 속성이 있기만 하면(false 여도) 디버그 키로
            // 서명했다(H-A08, 12-16)
            signingConfig = when {
                keyPropsFile.exists() -> signingConfigs.getByName("release")
                project.findProperty("chupchatDebugSign") == "true" -> signingConfigs.getByName("debug")
                else -> signingConfigs.getByName("release")
            }
        }
    }
}

dependencies {
    // 위 isCoreLibraryDesugaringEnabled 와 **짝**이다. 하나만 넣으면 빌드가 안 된다
    coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.1.4")
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

flutter {
    source = "../.."
}
