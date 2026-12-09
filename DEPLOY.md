# Deploying the Meshenger voice endpoint

> **Status: not deployed.** As of 2026-12-08 nothing is running this endpoint:
> nothing listens on TCP 10001, the address this guide used to name
> (`100.109.5.90`) is no longer on the tailnet, and no real Meshenger Android
> call has been tried. This file is the recipe for *when* it is deployed. It is
> not a record that it was. Don't call it live until a real phone call has been
> logged (see "Test from the phone").

You need: a Linux machine that stays on, the Meshenger app on the caller's phone,
and a network path from the phone to that machine (same Wi-Fi, or both on the
same Tailscale tailnet). Without that path the phone cannot reach the bot, so
this is not a door for strangers on the open internet.

## 1. Get the code

```bash
git clone https://github.com/cryptonomicsed-byte/mesh-voice.git
cd mesh-voice
```

## 2. Install dependencies

Pick one of the two modes.

**Conversation mode (the default).** Needs the shared voice pipeline from
agent-voice. It must be a version that has `pump_audio`
(agent-voice PR #1, not on agent-voice `main` until that PR is merged).

```bash
python3 -m pip install --user aiortc pynacl openai
python3 -m pip install --user -e ../agent-voice     # clone it next to this folder first
```

The speech models are extra installs that agent-voice lists under its `voice`
extra (speech-to-text, text-to-speech). `openai` is what talks to the model
server, so it is required in conversation mode.

**Greeting-only mode.** No agent-voice, no model, no `openai`. The bot answers
and plays one MP3.

```bash
python3 -m pip install --user aiortc pynacl
```

## 3. Make the bot's identity (once)

```bash
python3 -m pip install --user qrcode pillow
python3 gen_bot_qr.py --bot grok-bot --name "Grok Bot" --ip <tailnet-ip>
```

This writes the secret key to `~/.config/mesh-voice/grok-bot.key` and the QR
code to `qr/grok-bot.png`. The phone scans the QR. Keep the key file private and
never commit it.

## 4. Start the endpoint

`<tailnet-ip>` is the IP the phone will call: the machine's Tailscale IP (or its
LAN IP). Check it with `tailscale ip -4`.

**Conversation mode** (the default):

```bash
export LLM_BASE_URL=http://127.0.0.1:11434/v1   # any OpenAI-compatible model server
export LLM_API_KEY=local
export LLM_MODEL=<model-name>
nohup python3 mesh_voice.py \
  --bot grok-bot \
  --bind <tailnet-ip> \
  --card /path/to/card.json \
  > mesh-voice.log 2>&1 &
```

**Greeting-only mode:**

```bash
nohup python3 mesh_voice.py \
  --bot grok-bot \
  --bind <tailnet-ip> \
  --no-agent --greeting greeting.mp3 \
  > mesh-voice.log 2>&1 &
```

The bot reads its key from `~/.config/mesh-voice/<bot>.key`. `--key-hex <64 hex
chars>` also works, but it puts the secret in the process list, so prefer the
key file.

If the start command is wrong, the program exits right away with a one-line
reason (for example a missing card file, `--greeting` used without
`--no-agent`, or agent-voice not installed). Read `mesh-voice.log`.

Check it's listening:

```bash
tail -3 mesh-voice.log
# expect: [grok-bot] mode: conversation (generic)    (or: mode: greeting only)
#         [grok-bot] listening on <tailnet-ip>:10001
```

`--offline` makes the bot refuse to start unless the model server, the
speech-to-text model and Piper text-to-speech are all local (a Tailscale
address counts as local). Without `--offline`, do not describe the bot as
working without internet.

## 5. Test from the phone

1. Open the Meshenger app. The **Grok Bot** contact should flip to **online**
   (the app pings the endpoint; a pong proves the crypto works).
2. Tap the contact, then **Call**. The bot auto-answers. In conversation mode it
   speaks the card's opening line and then answers what you say; in
   greeting-only mode it plays the MP3.
3. Hang up from either side.
4. Write down the date, the phone, how it was connected and what you heard.
   That log is the proof; until it exists, the endpoint is "not verified".

## What works and what is proven

- The automated tests (`python -m pytest -q`) place a simulated phone call on
  one machine with the speech models faked. That proves the signalling,
  the media path and the pipeline hook. It does not prove a real Android
  call, real speech models, or a network between two devices.
- Not yet tried: a call from the real Meshenger Android app.

## Keeping it running

The `nohup ... &` survives the terminal closing but not a reboot. After a
reboot, run step 4 again. (A systemd unit is the next step once a real call
has worked.)
