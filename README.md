# NiriMote

**Your niri desktop, in your pocket.** NiriMote turns an Android phone into an animated control panel and remote for a PC running the [niri](https://github.com/YaLTeR/niri) Wayland compositor: live system stats, now-playing controls, niri workspaces and windows, a touchpad and keyboard, notifications, per-app volume, file and link sending, and more, all over your Wi-Fi and encrypted.

It is not a second monitor. It is a dashboard and remote control that sits next to your screen.

<p align="center">
  <img src="docs/screenshots/home.png" width="15%" alt="Home">
  <img src="docs/screenshots/system.png" width="15%" alt="System">
  <img src="docs/screenshots/windows.png" width="15%" alt="Windows">
  <img src="docs/screenshots/control.png" width="15%" alt="Control">
  <img src="docs/screenshots/pad.png" width="15%" alt="Touchpad and keyboard">
  <img src="docs/screenshots/settings.png" width="15%" alt="Settings">
</p>

> All screenshots use **simulated demo data** (`nirimote serve --demo`), rendered in a headless browser.

## Features

- **Home**: clock, CPU / memory / GPU (or disk) rings, a now-playing card with cover art, seek bar and transport controls, a volume slider, a live network graph and your PC's **notifications**.
- **System**: CPU and memory history, per-core bars, network throughput, GPU load and VRAM, disks, uptime, temperature, and top processes. Tap a process and confirm to **end it** (your own processes only).
- **Windows (niri)**: a **screen preview**, workspace chips, every window grouped by workspace, tap to focus, **move a window to another workspace**, close it with a confirmation tap, and quick actions (Overview, Screenshot, Maximize, Fullscreen, Float, Screen off).
- **Control**: output volume, microphone and **volume per app**, brightness, your shortcut buttons (editable from the phone if you allow it), the clipboard bridge, **file and link sending**, and power actions that need a long press.
- **Pad**: a **touchpad** (move, tap to click, two-finger scroll and right-click, hold to drag), mouse buttons, a text box, sticky Ctrl / Alt / Shift / Super and common keys.
- **Alerts and dimming**: toast and vibration when CPU, memory or temperature stay above your limit, and a screen dim after 1, 5 or 15 minutes.
- **Several PCs**: save more than one PC in the app and switch with a tap.
- **Look and feel**: animated aurora background, smooth gauges and charts, swipe navigation, six accent colours, landscape layout, reduced-motion support. *Lite* mode turns off blur and slows animations for older phones, and *Auto* switches it on by itself if the first seconds run below about 25 FPS.
- **No cloud**: no account and no telemetry. Everything stays on your local network.

## How it works

```
 Android phone                                   Your PC (Arch + niri)
┌─────────────────────────────┐   TLS, pinned   ┌────────────────────────────┐
│ NiriMote app                │ ──────────────► │ nirimote agent (Python)    │
│  WebView ◄─► local relay    │   HTTPS + WSS   │  - serves the web panel    │
│  127.0.0.1:<port>           │ ◄────────────── │  - pairing + tokens        │
│  (checks the certificate    │   live state    │  - psutil, niri msg, wpctl,│
│   fingerprint you approved) │                 │    playerctl, ydotool, ... │
└─────────────────────────────┘                 └────────────────────────────┘
```

- The **agent** (`agent/`) is a small FastAPI server. It collects data, runs a fixed set of actions and serves the panel UI over HTTPS with its own self-signed certificate.
- The **panel** (`agent/nirimote/web/`) is plain HTML, CSS and JavaScript with no build step and no external fonts or CDNs.
- The **Android app** (`android/`) is a thin Kotlin shell. It finds your PC, shows its certificate fingerprint for you to approve once, pins it, and then shows the panel full screen. A tiny relay inside the app adds the TLS and the pin check, so the WebView never talks to the network on its own.

## Requirements

**PC**: Linux with Python 3.10+. Everything below is optional except Python; a feature hides itself when its tool is missing.

| Feature | Arch package |
| --- | --- |
| niri windows and workspaces | `niri` (the agent must run inside the niri session) |
| Volume and microphone | `wireplumber` (`wpctl`) |
| Volume per app | `libpulse` (`pactl`, with `pipewire-pulse`) |
| Now playing | `playerctl` |
| Clipboard bridge | `wl-clipboard` |
| Brightness | `brightnessctl` |
| Touchpad, keys | `ydotool` (see below) |
| Typing text (keeps your layout) | `wtype` |
| Screen preview | `grim` |
| Notifications | `systemd` (`busctl`), any notification daemon |
| Open links | `xdg-utils` |
| Install the agent | `python-pipx` |

**Phone**: Android 7.0 (API 24) or newer, on the same Wi-Fi as the PC. 4 GB of RAM is plenty: the phone only displays the panel.

## Quick start

### 1. Install and run the agent

```bash
sudo pacman -S --needed python-pipx playerctl wireplumber wl-clipboard git
git clone https://github.com/Sebastian320CA/NiriMote.git
cd NiriMote
pipx install ./agent          # or: pipx install --force ./agent   to upgrade
nirimote serve
```

On the first run the agent creates its certificate and, because no phone is paired yet, opens a pairing window and prints a 6-digit code, the certificate fingerprint and a QR code. Want to look first without niri or a phone? Run `nirimote serve --demo` and open `https://127.0.0.1:8765` in a browser (accept the certificate warning).

### 2. Install the Android app

Download [`dist/NiriMote-0.2.0.apk`](dist/NiriMote-0.2.0.apk) on the phone (`https://github.com/Sebastian320CA/NiriMote/raw/main/dist/NiriMote-0.2.0.apk`) and open it. Android asks you to allow installs from your browser or file manager. The APK is signed with a debug key, meant for personal sideloading. It updates version 0.1 in place.

### 3. Connect (and verify the certificate)

1. Open NiriMote. Your PC appears under **Nearby PCs**; tap it. If it does not, type its address, for example `192.168.0.26:8765`, and tap **Connect**.
2. The app shows the PC's certificate fingerprint, like `A1B2 C3D4 E5F6 0718`. Compare it with the fingerprint printed by the agent. If they match, tap **They match**. The app now only trusts that certificate for this PC.
3. Enter the 6-digit code. Pairing is closed by default; run `nirimote code` on the PC to open a 2-minute window and get a code.

If you upgrade from version 0.1, open the app once: it notices that your PC now offers encryption and asks you to verify it. Pair again afterwards.

### 4. Start it with your session

With `niri-session` (recommended):

```bash
mkdir -p ~/.config/systemd/user
cp packaging/nirimote.service ~/.config/systemd/user/
systemctl --user enable --now nirimote.service
journalctl --user -u nirimote -f      # security log: pairing, sessions, power actions
```

Without it, add this line to `~/.config/niri/config.kdl` (see `packaging/niri-snippet.kdl`):

```kdl
spawn-at-startup "nirimote" "serve"
```

If you use a firewall, allow TCP `8765` from your own network only (and UDP `5353` for automatic discovery). With ufw:

```bash
sudo ufw allow from 192.168.0.0/24 to any port 8765 proto tcp comment 'NiriMote'
```

### Optional: touchpad and keyboard

Pointer movement, clicks and special keys use `ydotool`, which needs its daemon and access to `/dev/uinput`:

```bash
sudo pacman -S ydotool wtype
systemctl --user enable --now ydotool.service
```

If your package does not ship that user service, start `ydotoold` yourself (for example from niri's `spawn-at-startup`).

If the touchpad does nothing, check that the service runs and that your user may write to `/dev/uinput` (the `input` group on many setups). Typing text uses `wtype` when present, so your keyboard layout is respected.

## Command line

| Command | What it does |
| --- | --- |
| `nirimote serve [--host H] [--port P] [--demo] [--no-tls]` | Run the agent (default `0.0.0.0:8765`, TLS on). |
| `nirimote code` | Open a 2-minute pairing window and show the code, fingerprint and QR. |
| `nirimote devices` | List paired phones and when each was last seen. |
| `nirimote revoke ID` / `--all` | Remove a phone (it is disconnected immediately). |

## Configuration

The agent creates `~/.config/nirimote/config.json` (permissions `600`) on first run. Restart the agent after editing it.

```json
{
  "port": 8765,
  "tls": true,
  "upload_dir": "~/Downloads/NiriMote",
  "max_upload_mb": 200,
  "permissions": {
    "input": true,
    "clipboard_read": true,
    "clipboard_write": true,
    "notifications": true,
    "screen_preview": true,
    "upload": true,
    "open_links": true,
    "kill_process": true,
    "edit_shortcuts": false
  },
  "shortcuts": [
    { "id": "term", "label": "Terminal", "icon": "terminal", "command": "foot" }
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

- **permissions**: switch off anything you do not want a paired phone to do. A disabled feature disappears from the panel and the agent refuses it even if asked. `edit_shortcuts` is off by default because it lets a phone define commands.
- **shortcuts** run a shell command on the PC. The phone only sends the shortcut `id`. Icons: `bolt`, `camera`, `grid`, `globe`, `folder`, `terminal`, `music`, `code`, `mail`, `game`, `star`, `bell`, `lock`, `monitor`, `layers`, `sun`, `moon` and more (see `agent/nirimote/web/js/icons.js`).
- **power**: set `"enabled": false` to hide the whole card. Sleep, reboot, power off and log out need a long press and are confirmed again by the agent.
- Set `NIRIMOTE_CONFIG=/path/to/config.json` to use another file.

## Security

The short version: pairing is opt-in, traffic is encrypted, the phone pins your PC's certificate, and a stolen or lost phone can be cut off. The full model, with limits, is in [docs/SECURITY.md](docs/SECURITY.md).

- **Pairing is closed** until you run `nirimote code` (or on the very first run). The window lasts 2 minutes, works once, and closes after 5 wrong guesses, followed by a lockout of 30 seconds that doubles on each repeat up to 15 minutes.
- **Encrypted**: HTTPS and WSS with a self-signed ECDSA certificate that stays on your PC. The app asks you to compare a fingerprint once (like SSH) and refuses any other certificate afterwards. The app's WebView is also forbidden from using plain HTTP to anything except its own loopback relay.
- **Tokens**: 256-bit random, shown once; only the SHA-256 hash is stored. Revoke with `nirimote revoke`; connected phones are dropped on their next message.
- **Least power**: the phone can only trigger a fixed list of actions, with validated arguments. Shortcut commands and power commands live in your config, never on the phone (unless you enable `edit_shortcuts`). Uploads cannot overwrite files or escape the upload folder, links are limited to http and https, and only your own processes can be ended.
- **Owner-only endpoints** (`nirimote code`, `devices`, `revoke`) answer only to the PC itself, with a matching Host header and a custom header, which blocks DNS rebinding and web pages open on the PC.
- **Audit log**: pairing attempts, sessions, shortcuts, power actions, uploads, process kills and clipboard use are logged to the agent's output (the journal when run by systemd).
- **Do not** expose port 8765 to the internet or use the app on networks you do not trust. For use away from home, put the PC and phone on a VPN such as WireGuard or Tailscale.
- `--no-tls` exists for troubleshooting. The agent and the app both warn when it is used.

## Build the APK yourself

You need JDK 17 and the Android SDK (platform 35, build-tools 35.0.0).

```bash
cd android
echo "sdk.dir=$HOME/Android/Sdk" > local.properties
./gradlew assembleRelease
# output: android/app/build/outputs/apk/release/app-release.apk
```

For your own distribution, replace the debug signing config in `android/app/build.gradle.kts` with your keystore. Updating an installed app only works if the new APK is signed with the same key.

## Project layout

```
agent/               Python agent and the web panel
  nirimote/
    server.py        REST + WebSocket + static files, owner-only endpoints
    hub.py           state collection, permissions and action dispatch
    auth.py          pairing windows, lockout, tokens
    tls.py           self-signed certificate and fingerprints
    providers/       system, audio, media, niri, input, notifications, screen, extras, demo
    web/             index.html, css/, js/ (the panel UI)
android/             Kotlin shell app (Gradle)
  app/src/main/java/dev/nirimote/app/
    Tls.kt           certificate pinning (plain JVM, no Android imports)
    Relay.kt         loopback relay with TLS (plain JVM, no Android imports)
    ConnectActivity  choose a PC, approve its fingerprint
    MainActivity     full-screen panel, file picker, token bridge
packaging/           systemd unit and niri snippet
dist/                prebuilt APK
docs/                SECURITY.md and screenshots
```

## Status and known limits

This is version 0.2.0. What has been checked, and what has not:

- **Checked**: the agent's pairing window, lockout, tokens, revocation, local-only endpoints, TLS (verified against the agent's own certificate), every new action with valid and hostile input (path traversal, bad ids, `file://` and `javascript:` links), uploads, and the real system data collection. The panel in a headless Chromium: pairing errors, notifications, touchpad and keyboard messages, per-app volume, link sending, screen preview, moving windows, ending processes, settings. The certificate pinning and the relay on a plain JVM against a live agent, including the WebSocket upgrade, a wrong pin, and a plain-HTTP agent. Parsers for notifications and `pactl` output against sample data. The APK builds, is signed with the same key as 0.1, and reports the expected metadata.
- **Not yet checked**: running the APK on a physical phone or emulator (the connect screen, the fingerprint dialog, the file picker, the WebView on top of the relay), automatic PC discovery (mDNS) between the app and the agent, and the agent against a live niri session, `playerctl`, `wpctl`, `pactl`, `ydotool`, `wtype`, `grim`, `busctl`, `wl-clipboard` and `brightnessctl`. Those paths follow each tool's documented behavior but may need small fixes. Please open an issue with details if something misbehaves.
- Known limits: one active PC at a time, no QR scanner in the app, notifications appear in the app only while it is open, file transfer is phone to PC only, GPU stats cover NVIDIA (`nvidia-smi`) and AMD (sysfs) only, and a stolen unlocked phone with the app open can use everything you permitted.

## Ideas for later

QR pairing, notification forwarding while the app is closed, PC to phone file transfer, niri event stream instead of polling, per-device permissions.

## Credits and license

- niri is by [YaLTeR and contributors](https://github.com/YaLTeR/niri). NiriMote is an independent project and is not affiliated with it.
- Python libraries: [FastAPI](https://fastapi.tiangolo.com/), [Uvicorn](https://www.uvicorn.org/), [psutil](https://github.com/giampaolo/psutil), [python-zeroconf](https://github.com/python-zeroconf/python-zeroconf), [qrcode](https://github.com/lincolnloop/python-qrcode), [cryptography](https://cryptography.io/).
- The logo, icons and all artwork are original to this project. The panel uses your system fonts and loads nothing from the internet.

Released under the [MIT License](LICENSE).
