# NiriMote

**Your niri desktop, in your pocket.** NiriMote turns an Android phone into an animated control panel for a PC running the [niri](https://github.com/YaLTeR/niri) Wayland compositor: live system stats, now-playing controls, niri workspaces and windows, volume, shortcuts, clipboard and power actions, all over your Wi-Fi.

It is not a second monitor. It is a dashboard and remote control that sits next to your screen.

<p align="center">
  <img src="docs/screenshots/home.png" width="23%" alt="Home">
  <img src="docs/screenshots/system.png" width="23%" alt="System">
  <img src="docs/screenshots/windows.png" width="23%" alt="Windows">
  <img src="docs/screenshots/control.png" width="23%" alt="Control">
</p>

> All screenshots use **simulated demo data** (`nirimote serve --demo`), rendered in a headless browser.

## Features

- **Home**: clock, CPU / memory / GPU (or disk) rings, a now-playing card with cover art, seek bar and transport controls, a volume slider and a live network graph.
- **System**: CPU and memory history, per-core bars, network throughput, GPU load and VRAM, disk usage, top processes, uptime and temperature.
- **Windows (niri)**: workspace chips, every open window grouped by workspace, tap to focus, tap the close button twice to close, plus quick actions (Overview, Screenshot, Maximize, Fullscreen, Float, Screen off).
- **Control**: output volume and microphone, brightness (when the PC has a backlight), your own shortcut buttons, a text clipboard bridge (phone to PC and back) and power actions (lock, sleep, reboot, power off, log out) that need a long press.
- **Look and feel**: animated aurora background, smooth gauges and charts, swipe navigation, six accent colours, landscape layout, reduced-motion support.
- **Light on old phones**: a *Lite* mode turns off blur and slows animations. *Auto* picks it for weak devices and switches on by itself if the first seconds run below about 25 FPS.
- **Private by design**: no cloud, no account, no telemetry. Everything stays on your local network.

## How it works

```
 Android phone                             Your PC (Arch + niri)
┌──────────────────────┐   Wi-Fi (HTTP)   ┌────────────────────────────┐
│ NiriMote app         │ ───────────────► │ nirimote agent (Python)    │
│  - pick a PC (mDNS)  │   WebSocket      │  - serves the web panel    │
│  - full-screen       │ ◄─────────────── │  - pairing + tokens        │
│    WebView of panel  │   live state     │  - psutil, niri msg,       │
└──────────────────────┘                  │    wpctl, playerctl, ...   │
                                          └────────────────────────────┘
```

- The **agent** (`agent/`) is a small FastAPI server. It collects data, runs a fixed set of actions and serves the panel UI.
- The **panel** (`agent/nirimote/web/`) is plain HTML, CSS and JavaScript with no build step and no external fonts or CDNs.
- The **Android app** (`android/`) is a thin Kotlin shell: it finds your PC, keeps the screen on and shows the panel full screen. Because the UI comes from the agent, updating the agent updates the panel on the phone.

## Requirements

**PC**: Linux with Python 3.10+. Everything below is optional except Python; a feature simply hides itself when its tool is missing.

| Feature | Arch package |
| --- | --- |
| niri windows and workspaces | `niri` (agent must run inside the niri session) |
| Volume and microphone | `wireplumber` (`wpctl`) |
| Now playing | `playerctl` |
| Clipboard bridge | `wl-clipboard` |
| Brightness | `brightnessctl` |
| Install the agent | `python-pipx` |

**Phone**: Android 7.0 (API 24) or newer, on the same Wi-Fi as the PC. 4 GB of RAM is plenty: the phone only displays the panel.

## Quick start

### 1. Install and run the agent

```bash
sudo pacman -S --needed python-pipx playerctl wireplumber wl-clipboard
git clone https://github.com/Sebastian320CA/NiriMote.git
cd NiriMote
pipx install ./agent
nirimote serve
```

The agent prints a 6-digit pairing code, the addresses of your PC, and a QR code. Want to look first without niri or a phone? Run `nirimote serve --demo` and open `http://127.0.0.1:8765` in a browser.

### 2. Install the Android app

Copy [`dist/NiriMote-0.1.0.apk`](dist/NiriMote-0.1.0.apk) to your phone (or download it from the GitHub releases page) and open it. Android will ask you to allow installing apps from your file manager or browser. The APK is signed with a debug key, so it is meant for personal sideloading.

### 3. Connect

1. Open NiriMote. Your PC appears under **Nearby PCs**; tap it. If it does not, type the address by hand, for example `192.168.1.20:8765`.
2. Enter the 6-digit code. If you lost it, run `nirimote code` on the PC to get a fresh one.
3. Done. The phone remembers the PC and the pairing token.

You can also open `http://<pc-address>:8765/` in any phone browser; the panel works there too, minus the full-screen and keep-awake niceties of the app.

### 4. Start it with your session

With `niri-session` (recommended):

```bash
mkdir -p ~/.config/systemd/user
cp packaging/nirimote.service ~/.config/systemd/user/
systemctl --user enable --now nirimote.service
```

Without it, add this line to `~/.config/niri/config.kdl` (see `packaging/niri-snippet.kdl`):

```kdl
spawn-at-startup "nirimote" "serve"
```

If you use a firewall, allow TCP `8765` (and UDP `5353` for automatic discovery) from your local network.

## Command line

| Command | What it does |
| --- | --- |
| `nirimote serve [--host H] [--port P] [--demo]` | Run the agent (default `0.0.0.0:8765`). |
| `nirimote code` | Ask the running agent for a fresh pairing code and QR. |
| `nirimote devices` | List paired phones. Revoke them from the app's Settings tab. |

## Configuration

The agent creates `~/.config/nirimote/config.json` (permissions `600`) on first run. Restart the agent after editing it.

```json
{
  "port": 8765,
  "shortcuts": [
    { "id": "term", "label": "Terminal", "icon": "terminal", "command": "foot" },
    { "id": "shot", "label": "Screenshot", "icon": "camera", "command": "niri msg action screenshot" }
  ],
  "power": {
    "enabled": true,
    "lock": "loginctl lock-session",
    "suspend": "systemctl suspend",
    "reboot": "systemctl reboot",
    "poweroff": "systemctl poweroff",
    "logout": "niri msg action quit --skip-confirmation"
  }
}
```

- **Shortcuts** run a shell command on the PC. The phone only sends the shortcut `id`; the command never leaves the PC. Available icons: `bolt`, `camera`, `grid`, `globe`, `folder`, `terminal`, `music`, `code`, `mail`, `game`, `star`, `bell`, `lock`, `monitor`, `layers`, `sun`, `moon`, and more (see `agent/nirimote/web/js/icons.js`).
- **Power**: set `"enabled": false` to hide the whole card, or remove a single action. Reboot, power off, sleep and log out need a long press on the phone and `confirm` on the API.
- Set `NIRIMOTE_CONFIG=/path/to/config.json` to use another file.

## Security

- A pairing code is random, valid for 5 minutes, single use, and replaced by a new one after 5 wrong tries. Pairing returns a 256-bit token. Only its SHA-256 hash is stored on the PC.
- Every API call and WebSocket session needs that token. Pairing codes can only be read from the PC itself (loopback).
- The phone can only trigger a fixed list of actions. niri actions are allow-listed and numeric ids are validated. Shortcuts and power commands come from your config file.
- **Traffic is plain HTTP on your local network** and is not encrypted. Anyone who can sniff your Wi-Fi could see panel data and steal the token. Use it only on a network you trust (your home Wi-Fi), or run it over a VPN such as WireGuard or Tailscale. Do not expose port 8765 to the internet.
- To remove a phone, use *Settings > Paired devices > Revoke* in the app, or *Forget this device* on the phone.

## Build the APK yourself

You need JDK 17 and the Android SDK (platform 35, build-tools 35.0.0).

```bash
cd android
echo "sdk.dir=$HOME/Android/Sdk" > local.properties
./gradlew assembleRelease
# output: android/app/build/outputs/apk/release/app-release.apk
```

For your own distribution, replace the debug signing config in `android/app/build.gradle.kts` with your keystore.

## Project layout

```
agent/               Python agent and the web panel
  nirimote/
    server.py        REST + WebSocket + static files
    hub.py           state collection and action dispatch
    auth.py          pairing codes and tokens
    providers/       system, audio, media, niri, extras, demo
    web/             index.html, css/, js/ (the panel UI)
android/             Kotlin shell app (Gradle)
packaging/           systemd unit and niri snippet
dist/                prebuilt APK
docs/screenshots/    images used in this README
```

## Status and known limits

This is version 0.1.0. What has been checked, and what has not:

- **Checked**: the agent's pairing, REST and WebSocket flow; allow-list and input validation; the panel in a headless Chromium (phone portrait, landscape, Lite mode, accent colours); the agent's real system data collection; the APK builds, is signed, and reports the expected package metadata.
- **Not yet checked**: running the APK on a physical phone or emulator, automatic PC discovery (mDNS) between the app and the agent, and the agent against a live niri session, `playerctl`, `wpctl`, `wl-clipboard` and `brightnessctl`. Those paths follow each tool's documented output but may need small fixes. Please open an issue with details if something misbehaves.
- No HTTPS yet, no QR scanner in the app, one PC at a time, GPU stats cover NVIDIA (`nvidia-smi`) and AMD (sysfs) only.

## Ideas for later

Touchpad and keyboard remote, notification mirroring, per-app volume, process kill, HTTPS with a pinned certificate, QR pairing, multiple PCs.

## Credits and license

- niri is by [YaLTeR and contributors](https://github.com/YaLTeR/niri). NiriMote is an independent project and is not affiliated with it.
- Python libraries: [FastAPI](https://fastapi.tiangolo.com/), [Uvicorn](https://www.uvicorn.org/), [psutil](https://github.com/giampaolo/psutil), [python-zeroconf](https://github.com/python-zeroconf/python-zeroconf), [qrcode](https://github.com/lincolnloop/python-qrcode).
- The logo, icons and all artwork are original to this project. The panel uses your system fonts and loads nothing from the internet.

Released under the [MIT License](LICENSE).
