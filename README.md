<div align="center">

# 掷硬币 · Coin Flip

**Android 3D 掷硬币与掷骰子应用。真实刚体物理，硬币正反面概率各为 1/2，骰子每个点数概率各为 1/6。**

![Version](https://img.shields.io/badge/version-1.5.1-2f5aa8)
![Platform](https://img.shields.io/badge/Android-8.0%2B-3ddc84?logo=android&logoColor=white)
![Three.js](https://img.shields.io/badge/Three.js-0.188-000000?logo=threedotjs)
![Rapier](https://img.shields.io/badge/Rapier-0.21-c9772f)
![License](https://img.shields.io/badge/license-MIT-3b7a57)
![TypeScript](https://img.shields.io/badge/TypeScript-7-3178c6?logo=typescript&logoColor=white)

**简体中文** | [English](./README_EN.md)

<a href="docs/demo.mp4"><img src="docs/images/demo.webp" width="820" alt="演示：单枚投掷、四款硬币、三种上色、慢动作、硬币与骰子同投、100 枚硬币、底盘与语言切换、统计"></a>

[▶ 观看演示视频（60 帧，有声）](docs/demo.mp4)

</div>

---

## 功能

| 功能 | 说明 |
|---|---|
| 硬币 | 1～100 枚同时投掷，共四款：DeepSeek、Claude、Gemini、GPT，在设置中切换 |
| 骰子 | 0～30 颗，可与硬币同时投掷，默认不放骰子 |
| 力度 | 按住按钮蓄力，松手抛出；也可以在画面上向上滑动投掷 |
| 结果 | 显示正反面数量、每颗骰子的点数与合计 |
| 统计 | 累计正面率曲线、点数分布、最长连续同面和最近投掷，可随时清空 |
| 外观 | 墨蓝、炭灰、酒红、驼色四种底盘 |
| 语言 | 简体中文、繁體中文、English，首次打开跟随系统 |
| 其他 | 撞击音效与震动、慢动作、三档画质 |

应用不申请联网权限，投掷记录只保存在本机。

## 硬币

![四款硬币的正面与反面](docs/images/coins.webp)

| 款式 | 正面 | 反面 |
|---|---|---|
| DeepSeek（默认） | 蓝发女仆 | 海面喷水的小鲸鱼 |
| Claude | 橙发少女 | 像素小螃蟹 |
| Gemini | 异色瞳猫耳少女 | 一对猫爪与四角星 |
| GPT | 白发龙角少女 | 涉水的白龙 |

人物头像一面为正面，“COIN FLIP”字样一面为反面。图案均为立体浮雕，底面和币缘为银色金属。

![银色、点缀、彩色三种上色](docs/images/finishes.webp)

上色有三种：银色、点缀（只给眼睛、头饰等处上色）、彩色（默认），在设置中切换。

## 公平性

结果由两部分组成：物理模拟决定物体以哪一侧落定，随机数决定图案贴在哪一侧。

1. 松手、力度确定之后，才从系统的加密级随机源 `crypto.getRandomValues` 取随机数。
2. 每枚硬币取 1 个随机比特，决定离手前是否多翻半圈。每颗骰子从立方体的 24 种朝向中等概率选一种，每个点数恰好对应 4 种。
3. 物理线程不接触图案和点数，随机数也不传给物理线程，两者相互独立。飞行途中不修改结果。

因此，无论力度、起手面和碰撞过程如何，硬币正反面的概率都是 1/2，骰子每个点数的概率都是 1/6。

测试结果：

| 项目 | 样本 | 结果 |
|---|---|---|
| 随机比特正面率 | 50,000,000 | 0.500047（z = 0.67） |
| 骰子点数分布 | 6,000,000 | 卡方 2.5（5 自由度，99% 临界值 15.1） |
| 画面与统计逐个核对，每次 100 枚硬币 | 2,200 枚硬币、180 颗骰子 | 不一致 0 |

应用内的“设置 → 随机源检测”可以现场生成 1,000,000 个结果进行检查。

## 性能

iQOO Neo7 SE（Android 16，120 Hz）实测，自动画质：

| 数量 | 平均帧率 |
|---|---|
| 1 枚硬币 | 114～119 fps |
| 20 枚硬币 + 6 颗骰子 | 117～119 fps |
| 100 枚硬币 + 30 颗骰子 | 113～116 fps |

画面静止时停止渲染。

## 构建

需要 Node.js 22.6 或更高版本、JDK 17 和 Android SDK 36。

```bash
npm --prefix web ci
bash android/build.sh
```

安装包输出到 `dist/`。SDK 不在默认位置时，在 `android/local.env` 中设置：

```bash
export JAVA_HOME="/path/to/jdk-17"
export ANDROID_HOME="/path/to/android-sdk"
```

没有 `keys/keystore.properties` 时使用本机调试证书签名，仅适合自用。

在浏览器中预览：

```bash
npm --prefix web run dev
```

然后打开 `http://127.0.0.1:5195`。

## 测试

在 `web` 目录下运行：

```bash
# 随机源与骰子朝向检验
node --experimental-strip-types test/bits.ts

# 刚体模拟检验：硬币数 骰子数 秒数
node --experimental-strip-types test/physics.ts 100 30 30
```

`tools/` 中的 Python 脚本依赖 Playwright、Pillow、NumPy、SciPy 和 OpenCV。

## 结构

```
web/src/core    随机源、公平抽取、刚体模拟、物理线程
web/src/scene   硬币、骰子、托盘、镜头、轨迹播放
web/src/ui      弹层、数量输入、结果与统计
web/src/i18n.ts 三种语言的文案
web/test        概率与物理检验
android         Kotlin 外壳：本地加载页面、震动、刷新率、状态栏
tools           贴图与图标生成、截图、录制和真机测试脚本
```

新增语言：在 `web/src/i18n.ts` 的 `LANGUAGES` 中添加名称并补一份文案，缺项会在类型检查时报错。

## 说明

硬币为虚构的纪念币样式，不对应任何国家或地区的流通货币。

这是个人作品，硬币上的人物为拟人形象。本项目与 DeepSeek、Anthropic、Google、OpenAI 无关，也未获其认可或赞助。相关名称归各自所有者所有。

## 许可证

[MIT](./LICENSE)
