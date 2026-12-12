# NiriMote security model

NiriMote lets a phone control your PC, so the design starts from one question: what can someone do if they reach port 8765, if they sniff your Wi-Fi, or if they steal your phone? This page lists the protections, what each one stops, and what it does not.

## Assets and who we defend against

- **Your PC**: running commands, typing, closing windows, powering it off, reading the clipboard and screen.
- **Your data in transit**: stats, notifications, window titles, clipboard text, screen previews.
- **Attackers considered**: another device on your Wi-Fi, someone sniffing or spoofing traffic on it, a malicious web page open on your PC or phone, a lost or stolen phone.
- **Not considered**: malware already running as you on the PC (it can read `config.json` and the key, and do anything you can), a compromised router that also controls what you see on the PC's screen when you compare fingerprints, and physical access to an unlocked PC.

## Controls

### 1. Pairing is opt-in and rate limited

| Threat | Control |
| --- | --- |
| A device on your network guesses the 6-digit code | Pairing is closed by default. `nirimote code` opens a window that lasts 2 minutes, accepts one success, and closes after 5 wrong guesses. Wrong guesses start a lockout of 30 s that doubles each time (max 15 min) and blocks even the right code. The odds of guessing in one window are 5 in 1,000,000. |
| Someone with a stale code | Codes are single use and expire. |
| A phone you did not mean to pair | Pairing needs the code from your PC's screen, and every pairing is logged with the source address. |

### 2. Encryption and certificate pinning

- The agent serves HTTPS and WSS with a self-signed ECDSA P-256 certificate created on first run (`~/.config/nirimote/agent-cert.pem`, key `agent-key.pem` with mode `600`).
- The app does **not** trust certificate authorities for your PC. When you add a PC, it shows the SHA-256 fingerprint (first 8 bytes) and you compare it with the one on your PC (`nirimote code` prints it). If you approve, the app stores the full fingerprint and from then on rejects any other certificate. This is the same trust-on-first-use model as SSH, with a human comparison to close the first-use gap.
- The check lives in the app's own code (`Tls.kt`, `Relay.kt`), in a relay on the phone's loopback interface that the WebView talks to. It does not depend on how a given WebView version handles self-signed certificates, and it covers WebSockets.
- The app's network security config forbids cleartext HTTP in the WebView to anything except `127.0.0.1` and `localhost` (the relay). A PC running with `--no-tls` can still be added, but only after a clear warning, and it is listed as "NOT encrypted".
- If the certificate later changes, the app refuses to connect and tells you. You then decide: reinstalled the agent, or interception.

**Limit**: the fingerprint comparison protects you only if you actually compare it. A short fingerprint is easier to read; it still takes about 2^64 work to forge a matching one.

### 3. Tokens

- 256 bits from `secrets.token_urlsafe(32)`. Shown once at pairing. The agent stores only the SHA-256 hash, compared in constant time.
- Every REST call needs `Authorization: Bearer ...`; every WebSocket session needs an `auth` message within 8 seconds.
- `nirimote revoke ID` or the app's Settings removes a token. A connected phone is dropped on its next message. Each device shows when it was last seen.
- In the app, the token is kept in the app's private storage. In a browser it is in `localStorage`.

### 4. What a paired phone can do

A paired phone is trusted, but only for a fixed list of actions with validated arguments (integers are range-checked, enums are allow-listed, text is length-limited):

- niri actions come from an allow-list; there is no generic "run a niri command".
- Shortcuts and power commands are defined in `config.json` on the PC. The phone sends only an id. Reboot, power off, sleep and log out need a long press and a second confirmation inside the agent.
- Uploads: names are reduced to a single safe component, files are created exclusively (never overwrite), size is capped (default 200 MB) and written only to the upload folder.
- Links: only `http` and `https` are opened.
- Ending a process: only your own processes, never PID 1, the agent, or its parents; the signal is SIGTERM.
- Screen previews are throttled and low resolution.
- `config.json` `permissions` switch features off per PC. `edit_shortcuts` is off by default.

**Limit**: input injection (touchpad and keyboard) is as powerful as sitting at the PC. Turn `permissions.input` off if you do not need it. A stolen phone with the app open has the same access you have granted to your phone.

### 5. Owner-only endpoints

`/api/local/*` (open pairing, list and revoke devices) answer only when the TCP peer is loopback, the `Host` header is a loopback name, and the request carries `X-NiriMote-Local: 1`. The Host check stops DNS rebinding; the custom header forces a CORS preflight, so a web page open on your PC cannot call them.

### 6. Web hardening

Content-Security-Policy limits the panel to its own origin, `X-Content-Type-Options: nosniff`, no referrer, `Cross-Origin-Resource-Policy: same-origin`, HSTS when TLS is on. The panel loads no third-party code, fonts or images.

### 7. Logging

An audit log records pairing windows and attempts (with source IP), sessions, shortcut runs, power actions, uploads, process ends, clipboard use and blocked actions. Run the agent under systemd and read it with `journalctl --user -u nirimote`.

## Residual risks and advice

- **Malware on the PC** can read your token hashes and key. Keep the PC healthy.
- **Lost phone**: run `nirimote revoke --all` (or revoke the one device) from the PC. Put a screen lock on the phone.
- **Public or shared Wi-Fi**: encryption protects the content, but avoid pairing there, and do not leave the agent reachable from untrusted networks. Prefer a VPN. Bind to one interface with `nirimote serve --host <your-LAN-IP>` and restrict the firewall to your subnet.
- **Do not forward the port** on your router.
- **Updates**: this is version 0.2 and has not had an independent audit. Treat it as a home-network tool. Report problems privately before posting details publicly.
