<div align="center">

# Coin Flip · 掷硬币

**A 3D coin and dice tossing app for Android. Real rigid-body physics, with heads and tails at exactly 1/2 and every die number at exactly 1/6.**

![Version](https://img.shields.io/badge/version-1.5.0-2f5aa8)
![Platform](https://img.shields.io/badge/Android-8.0%2B-3ddc84?logo=android&logoColor=white)
![Three.js](https://img.shields.io/badge/Three.js-0.188-000000?logo=threedotjs)
![Rapier](https://img.shields.io/badge/Rapier-0.21-c9772f)
![License](https://img.shields.io/badge/license-MIT-3b7a57)
![TypeScript](https://img.shields.io/badge/TypeScript-7-3178c6?logo=typescript&logoColor=white)

[简体中文](./README.md) | **English**

<a href="docs/demo.mp4"><img src="docs/images/demo.webp" width="820" alt="Demo: single toss, four coins, three finishes, slow motion, coins with dice, 100 coins, tray colors and languages, statistics"></a>

[▶ Watch the demo (60 fps, with sound)](docs/demo.mp4)

</div>

---

## Features

| Feature | Details |
|---|---|
| Coins | Toss 1–100 at once. Four designs, DeepSeek, Claude, Gemini and GPT, selectable in Settings |
| Dice | 0–30, tossed together with coins. Off by default |
| Strength | Hold the button to charge and release to toss, or swipe up on the scene |
| Results | Heads and tails counts, each die's number and the total |
| Statistics | Share of heads over time, dice distribution, longest streak and recent tosses. Can be cleared at any time |
| Appearance | Four tray colors: ink blue, graphite, wine red and camel |
| Languages | Simplified Chinese, Traditional Chinese and English. Follows the system on first launch |
| Other | Impact sounds and vibration, slow motion, three graphics levels |

The app does not request network access. Toss history stays on the device.

## Coins

![Heads and tails of the four coins](docs/images/coins.webp)

| Design | Heads | Tails |
|---|---|---|
| DeepSeek (default) | Blue-haired maid | Whale spouting at sea |
| Claude | Orange-haired girl | Pixel crab |
| Gemini | Cat-eared girl with odd eyes | Two paw prints and four-pointed stars |
| GPT | White-haired girl with dragon horns | White dragon wading in water |

The portrait side is heads and the “COIN FLIP” side is tails. All designs are in relief on a silver metal field and rim.

![Silver, accent and color finishes](docs/images/finishes.webp)

Three finishes are available in Settings: silver, accent (color only on eyes, ornaments and similar details) and color (default).

## Fairness

Each result has two parts: physics decides which side of the object faces up, and a random number decides which design is on that side.

1. Random numbers are drawn from the system's cryptographic source, `crypto.getRandomValues`, only after the button is released and the strength is fixed.
2. Each coin takes one random bit, which decides whether it makes an extra half turn before leaving the hand. Each die takes one of a cube's 24 orientations with equal probability, and every number corresponds to exactly 4 of them.
3. The physics thread never sees the designs or numbers, and the random values are never passed to it, so the two are independent. Results are not altered in flight.

Heads and tails are therefore 1/2 each, and every die number is 1/6, whatever the strength, starting side or collisions.

Test results:

| Test | Sample | Result |
|---|---|---|
| Share of heads in random bits | 50,000,000 | 0.500047 (z = 0.67) |
| Dice distribution | 6,000,000 | Chi-square 2.5 (5 degrees of freedom, 99% critical value 15.1) |
| Scene checked against counts, 100 coins per toss | 2,200 coins and 180 dice | 0 mismatches |

"Settings → Random source test" in the app generates 1,000,000 results on the spot.

## Performance

Measured on an iQOO Neo7 SE (Android 16, 120 Hz) with automatic graphics:

| Objects | Average frame rate |
|---|---|
| 1 coin | 114–119 fps |
| 20 coins + 6 dice | 117–119 fps |
| 100 coins + 30 dice | 113–116 fps |

Rendering stops when the scene is still.

## Build

Requires Node.js 22.6 or later, JDK 17 and Android SDK 36.

```bash
npm --prefix web ci
bash android/build.sh
```

The APK is written to `dist/`. If the SDK is not in the default location, set it in `android/local.env`:

```bash
export JAVA_HOME="/path/to/jdk-17"
export ANDROID_HOME="/path/to/android-sdk"
```

Without `keys/keystore.properties`, the APK is signed with the local debug certificate and is suitable for personal use only.

To preview in a browser:

```bash
npm --prefix web run dev
```

Then open `http://127.0.0.1:5195`.

## Tests

Run in the `web` directory:

```bash
# Random source and dice orientations
node --experimental-strip-types test/bits.ts

# Rigid-body simulation: coins, dice, seconds
node --experimental-strip-types test/physics.ts 100 30 30
```

The Python scripts in `tools/` need Playwright, Pillow, NumPy, SciPy and OpenCV.

## Structure

```
web/src/core    Random source, fair draws, rigid-body simulation, physics thread
web/src/scene   Coins, dice, tray, camera, playback
web/src/ui      Sheets, amount input, results and statistics
web/src/i18n.ts Text in three languages
web/test        Probability and physics tests
android         Kotlin shell: local page loading, vibration, refresh rate, status bar
tools           Texture and icon generation, screenshots, recording and device tests
```

To add a language, add its name to `LANGUAGES` in `web/src/i18n.ts` and supply the messages. Missing entries fail the type check.

## Notice

The coin is a fictional commemorative design made for this project. It does not represent the currency of any country or region.

This is a personal project, and the characters are personifications. It is not affiliated with, endorsed by or sponsored by DeepSeek, Anthropic, Google or OpenAI. All names belong to their respective owners.

## License

[MIT](./LICENSE)
