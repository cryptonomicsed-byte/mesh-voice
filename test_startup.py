"""Start-up checks and call cleanup for mesh_voice (review fixes for PR #1).

These need no speech models and no network. Run: python -m pytest -q
"""
import asyncio
import json
import os
import sys

import pytest
from aiortc import AudioStreamTrack, RTCPeerConnection

import mesh_voice
from mesh_crypto import encode_frame, encrypt_message, public_key_from_seed

pytest.importorskip("agent_voice")


# --- --offline -------------------------------------------------------------

def _local_env(tmp_path, base_url):
    voice = tmp_path / "v.onnx"
    voice.write_bytes(b"x")
    return {"LLM_BASE_URL": base_url, "AGENT_VOICE_PIPER_VOICE": str(voice)}


@pytest.mark.parametrize("host,ok", [
    ("100.98.202.36", True),      # a Tailscale address: only reachable on the tailnet
    ("100.64.0.1", True),         # bottom of 100.64.0.0/10
    ("100.127.255.254", True),    # top of 100.64.0.0/10
    ("100.63.255.255", False),    # just below the tailnet range: public internet
    ("100.128.0.1", False),       # just above it: public internet
    ("8.8.8.8", False),
    ("192.168.1.20", True),
    ("127.0.0.1", True),
])
def test_offline_treats_tailnet_as_local_but_not_neighbouring_public_ranges(tmp_path, host, ok):
    env = _local_env(tmp_path, f"http://{host}:8080/v1")
    assert (mesh_voice.offline_problems("generic", env) == []) is ok


def test_offline_refuses_when_piper_cannot_start_and_pipeline_would_use_edge_tts(monkeypatch, tmp_path):
    """A Piper voice file that exists but cannot be loaded makes agent-voice fall
    back to cloud edge-tts. --offline must refuse that instead of starting."""
    import agent_voice.pipeline as ap
    env = _local_env(tmp_path, "http://127.0.0.1:11434/v1")
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("LLM_API_KEY", "local")
    monkeypatch.setattr(ap.Transcriber, "_load", lambda self: None)   # pretend STT is on disk
    monkeypatch.setattr("agent_voice.tts.PiperSynthesizer",
                        lambda path: (_ for _ in ()).throw(RuntimeError("piper not installed")))
    with pytest.raises(SystemExit) as exc:
        mesh_voice.build_pipeline_factory("bot", None, "generic", offline=True)
    assert "edge-tts" in str(exc.value)


# --- command-line errors ---------------------------------------------------

def test_missing_card_file_is_a_clear_error_not_a_traceback():
    with pytest.raises(SystemExit) as exc:
        mesh_voice.build_pipeline_factory("bot", "/no/such/card.json", "echo", offline=False)
    assert "card file not found: /no/such/card.json" in str(exc.value)


def test_unreadable_card_is_a_clear_error(tmp_path):
    bad = tmp_path / "card.json"
    bad.write_text("{not json")
    with pytest.raises(SystemExit) as exc:
        mesh_voice.build_pipeline_factory("bot", str(bad), "echo", offline=False)
    assert "cannot use card" in str(exc.value)


def test_greeting_without_no_agent_is_refused(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["mesh_voice.py", "--bot", "b", "--bind", "127.0.0.1",
                                      "--key-hex", "00" * 32, "--greeting", "hello.mp3"])
    with pytest.raises(SystemExit) as exc:
        mesh_voice.main()
    assert exc.value.code == 2
    assert "--greeting only applies with --no-agent" in capsys.readouterr().err


# --- call cleanup ----------------------------------------------------------

async def _start(seed, **kw):
    ep = mesh_voice.VoiceEndpoint("test-bot", seed, "127.0.0.1", 0, ring_seconds=0.05, **kw)
    server = await asyncio.start_server(ep.on_connect, "127.0.0.1", 0)
    return ep, server, server.sockets[0].getsockname()[1]


async def _send(writer, bot_pub, phone_seed, obj):
    writer.write(encode_frame(encrypt_message(json.dumps(obj).encode(), bot_pub, phone_seed)))
    await writer.drain()


async def _until(cond, timeout=10):
    for _ in range(int(timeout / 0.05)):
        if cond():
            return True
        await asyncio.sleep(0.05)
    return False


async def test_call_is_dropped_when_media_never_connects():
    seed, phone_seed = os.urandom(32), os.urandom(32)
    ep, server, port = await _start(seed, connect_timeout=0.5)
    pc = RTCPeerConnection()
    pc.addTrack(AudioStreamTrack())
    pc.createDataChannel("data")
    await pc.setLocalDescription(await pc.createOffer())
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        await _send(writer, public_key_from_seed(seed), phone_seed,
                    {"action": "call", "offer": pc.localDescription.sdp})
        # The phone never applies the answer, so media can never connect.
        assert await _until(lambda: len(ep.calls) == 1), "call was never registered"
        assert await _until(lambda: len(ep.calls) == 0), "stuck call was never cleaned up"
        assert ep._tasks == {}
    finally:
        writer.close()
        await pc.close()
        server.close()


async def test_call_is_dropped_when_the_offer_is_garbage():
    seed, phone_seed = os.urandom(32), os.urandom(32)
    ep, server, port = await _start(seed)
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        await _send(writer, public_key_from_seed(seed), phone_seed,
                    {"action": "call", "offer": "this is not an SDP offer"})
        await asyncio.sleep(0.5)
        assert ep.calls == [] and ep._tasks == {}
    finally:
        writer.close()
        server.close()
