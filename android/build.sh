#!/usr/bin/env bash
# 先构建网页，再打包安卓。需要 JDK 17 和 Android SDK 36。
# 工具链不在默认位置时，在 android/local.env 里 export JAVA_HOME、ANDROID_HOME（该文件不提交）。用法：./build.sh
set -euo pipefail
cd "$(dirname "$0")"
if [ -f local.env ]; then source ./local.env; fi
version=$(sed -n 's/.*versionName = "\(.*\)".*/\1/p' app/build.gradle.kts)
npm --prefix ../web run build
./gradlew --console=plain assembleRelease "$@"
mkdir -p ../dist
cp app/build/outputs/apk/release/app-release.apk "../dist/coin-flip-$version.apk"
ls -la ../dist
