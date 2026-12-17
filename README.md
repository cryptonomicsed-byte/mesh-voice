# mesh-voice — Meshenger-compatible voice endpoint for bots

A user scans the bot's QR code with the [Meshenger](https://github.com/meshenger-app/meshenger-android)
app, taps the bot contact, hits call — and talks to the agent. No accounts, no
servers, no internet: the app calls the bot's IP directly, exactly like
calling another Meshenger user.

## How it works

**QR code** (`gen_bot_qr.py`): encodes the exact contact JSON the Meshenger app
itself puts in QR codes — `{"name","public_key","addresses"}` — where the
public key is the bot's ed25519 identity and the addresses are the IPs the app
should call (TCP port 10001, `MainService.SERVER_PORT`). Each bot gets its own
keypair; the secret stays in `~/.config/mesh-voice/<bot>.key` (0600).

**Signaling** (`mesh_voice.py`): speaks the app's protocol byte-for-byte —
4-byte big-endian framing, `crypto_sign`+`crypto_box_seal` message crypto
(mirrors `Crypto.kt`), `ping`→`pong`, `call`→`ringing`→`connected`+SDP answer,
`keep_alive`, `dismissed`. The bot auto-answers; no human taps accept.

**Media**: standard WebRTC via aiortc. The app's SDP offer is answered, DTLS-SRTP
comes up, the user's audio arrives on an `audio` track, hangup arrives on the
`data` channel.

## Files

- `gen_bot_qr.py` — per-bot keypair + QR (`qr/<bot>.png`)
- `mesh_crypto.py` — Meshenger signaling crypto + framing (mirrors `Crypto.kt`, `PacketReader`/`PacketWriter`)
- `mesh_voice.py` — the endpoint: `--bot grok-bot --bind <tailnet-ip> [--port 10001]`
- `test_phone.py` — simulated Meshenger caller (aiortc + same crypto) for testing
- `venv/` — Python env (qrcode, pillow, pynacl, aiortc)

## Verified

- Full signaling handshake against the simulated caller: TCP connect →
  sealed `{"action":"call","offer"}` → `ringing` → `connected`+answer, with
  ed25519 mutual authentication (caller key checked on both ends). PASS.
- QR payload validated against the app's parser rules (`Contact.fromJSON`,
  `isValidName`, hex handling).

## Honest gaps

- **WebRTC media couldn't be tested in this sandbox** — it blocks UDP, and
  aiortc's ICE is UDP-only here. The offer/answer exchange itself works; on a
  normal host (e.g. grokbot-box) ICE will complete over the tailnet. Verify on
  deploy with a real Meshenger call.
- **Voice pipeline not yet built**: inbound audio → STT → agent → TTS →
  outbound audio track. The hook is `VoiceEndpoint.on_audio_track()`. TTS
  exists (`/opt/hatch/bin/tts`); STT needs a pick (faster-whisper); the agent
  brain needs a choice (DeepSeek is already wired via vault for HelixMain).
- **Deploy status** (updated 2026-12-16, 11:43 PM ET): running on Contabo,
  localhost only (`127.0.0.1:10001`); no real Meshenger call recorded. See
  "Deploy status" below.

## Deploy status

**Running on Contabo, localhost only (127.0.0.1:10001); no real Meshenger
call recorded.** (Updated 2026-12-16, 11:43 PM ET.)

**Server evidence.** Server output captured by the HelixMain ops audit on the
Contabo VPS (173.249.19.47) at `2026-12-17T05:41:12+01:00` (Dec 16,
11:41 PM ET):

- `systemctl status helix-mesh-voice`: unit "HelixMain Mesh-Voice (loopback
  127.0.0.1:10001)", enabled, `active (exited)` since 04:43:53 CET
  (10:43 PM ET); the launcher exited with status 0.
- `ss -ltnp`: `LISTEN 127.0.0.1:10001`, python pid 811.

The HelixMain ops status board (internal) records the same thing:
"helix-mesh-voice 10001 (unit is "active (exited)", child process runs)",
with helix-caddy on ports 80/443 and 4 cloudflared tunnels.

**Repo evidence (read on 2026-12-16):**

- No repo names a `helix-mesh-voice` unit, and none mentions Caddy or
  Cloudflare for mesh-voice. The only unit in `HelixMain/Mesh-Voice`,
  `mesh-voice.service`, is a user unit for host `cue-51e0c7edd107` that binds
  `--bind 100.68.40.50` (lines 1 and 21). It is not the Contabo unit.
- `HelixMain/Mesh-Voice` does default to loopback: `mesh_voice.py` line 406
  `--bind` default `$MESH_VOICE_BIND` or `127.0.0.1`; `run-service.sh`
  line 11 "MESH_VOICE_BIND   bind IP   (default: 127.0.0.1)".
- `HelixMain/Helixmain` docs say mesh-voice runs on loopback on Contabo:
  `docs/openbot-connection-layer.md` line 27 "loopback `:10001` (proven on
  Contabo)" and line 136 "loopback-only: mesh-voice `127.0.0.1:10001`";
  `docs/install-and-recovery.md` line 68 "mesh-voice `127.0.0.1:10001`".
- `HelixMain/Agent-Mesh` `docs/deployment.md` line 21: Mesh-Voice Layer-2
  sidecar "on the same host (`127.0.0.1:10001 --layer2`). Agent-Mesh reaches
  it only through the relay, not by dialling this port."

**Checks from the agent box (2026-12-16, 11:21–11:24 PM ET).** No external
listener was reachable. This is expected for a service bound to loopback:

- GitHub, on this repo and on `HelixMain/Mesh-Voice`: 0 deployments,
  0 environments, 0 Actions workflows.
- The agent box: no mesh-voice process (`ps`), nothing on TCP 10001
  (`ss -ltnp`).
- Tailnet: Tailscale is not installed on the agent box and `localhost:1055`
  refuses connections, so no peer list. Direct connects to port 10001 on
  `100.109.5.90` (grokbot-box) and `100.68.40.50` got no answer.
- Contabo `173.249.19.47` from outside: ports 22, 80 and 443 answered; TCP
  10001 and 10002 did not. The ops audit reports the VPS firewall (ufw)
  allows only SSH, 80 and 443.
- `/home/box/mesh-voice.log` is an agent-voice (Nostr voice endpoint) log from
  2026-10-06 to 2026-10-11, including "card loaded … offerings: 7" and
  "subscribing to wss://omokoda.duckdns.org:3443". The helixmain roadmap's
  "mesh-voice on grokbot-box … card loaded, 7 offerings, subscribed to relay"
  matches that agent-voice log.

**Gap:**

- Localhost-only means Meshenger phones cannot reach it directly. The
  Meshenger app dials the address in its QR on TCP 10001, and `127.0.0.1`
  on the VPS is the VPS itself. Reaching it needs a bind the phone can reach
  (LAN or tailnet; the ops audit reports Tailscale is not installed on the
  VPS), or a relay or tunnel path. Whether any tunnel or relay path currently
  carries Meshenger calls to this service is not recorded.
- No call from a real Meshenger phone is recorded. Loopback tests with a
  simulated phone are the only call proof.

**To count as a working guest door:**

1. Give phones a path to the service: bind it to a LAN/tailnet address the
   phone can reach, or provide a relay/tunnel path that carries the call.
2. Make one real Meshenger call from a phone and log the date, phone, network
   and what was heard.
3. `DEPLOY.md` on this branch is out of date (it still names `100.109.5.90`).

## Add a bot

```bash
./venv/bin/python gen_bot_qr.py --bot <id> --name "<Display Name>" --ip <tailnet-ip>
# hand the user qr/<id>.png to scan; run mesh_voice.py --bot <id> --bind <tailnet-ip>
```
