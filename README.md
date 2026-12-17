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
- **Not deployed** (checked 2026-12-16, 11:23 PM ET). See "Deploy status"
  below.

## Deploy status

**Checked 2026-12-16, 11:21–11:24 PM ET: not deployed. Nothing was found
running this endpoint anywhere that could be checked.**

Evidence from that check:

- GitHub, on this repo and on `HelixMain/Mesh-Voice`: 0 deployments,
  0 environments, 0 Actions workflows.
- This box: no mesh-voice process (`ps`), and nothing listening on TCP 10001
  (`ss -ltnp`). The only mesh-voice copy here, `/home/box/mesh-voice/`, has a
  log with one line, `[grok-bot] listening on 127.0.0.1:10001` (a local test).
- Tailnet: the Tailscale client is not installed on this box and its SOCKS
  proxy at `localhost:1055` refuses connections, so the tailnet peer list
  could not be read. Direct TCP connects to port 10001 on the addresses the
  docs name (`100.109.5.90` grokbot-box, `100.68.40.50`) got no answer.
  On 2026-12-08, `100.109.5.90` was not in the tailnet peer list.
- Contabo VPS `173.249.19.47` (named on the status board): ports 22, 80 and
  443 answered; TCP 10001 and 10002 did not answer from this box. A firewall
  could also cause that, so this shows "not reachable", not proof that
  nothing runs there.
- `/home/box/mesh-voice.log` holds agent-voice (the Nostr voice endpoint)
  log lines from 2026-10-06 to 2026-10-11, including "card loaded … offerings:
  7" and "subscribing to wss://omokoda.duckdns.org:3443". The helixmain
  roadmap's line "mesh-voice on grokbot-box … card loaded, 7 offerings,
  subscribed to relay" matches that agent-voice log. mesh-voice itself has no
  relay code and, on this branch, no card loading.

**Not verified:** no call from a real Meshenger phone is recorded anywhere.
Loopback tests with a simulated phone are the only call proof.

**To go live:**

1. Pick a host that stays on and that the caller's phone can reach (same
   Wi-Fi/LAN, or the same Tailscale tailnet). Strangers on the open internet
   cannot reach a LAN/tailnet address, and the caller needs the Meshenger app.
2. Install and start it there. `DEPLOY.md` on this branch is out of date
   (it still names `100.109.5.90`). Draft PR #2 rewrites it with the status
   "not deployed" and current start commands.
3. Make one real Meshenger call from a phone and log the date, phone, network
   and what was heard. Only then call it deployed.

## Add a bot

```bash
./venv/bin/python gen_bot_qr.py --bot <id> --name "<Display Name>" --ip <tailnet-ip>
# hand the user qr/<id>.png to scan; run mesh_voice.py --bot <id> --bind <tailnet-ip>
```
