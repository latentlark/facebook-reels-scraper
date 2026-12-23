"""Unit tests for Whisper pre-VAD short-circuit and direct-first CDN media downloads."""
from __future__ import annotations
import types
from unittest.mock import patch

from src import transcribe as tr
from src import main as app


def test_pre_vad_skips_whisper_model_on_silence():
    silent = [0.0] * (16000 * 5)
    with patch.object(tr, "decode", return_value=silent), \
         patch.object(tr, "_vad_speech_secs", return_value=0.2), \
         patch.object(tr, "_model", side_effect=AssertionError("Whisper model must not be loaded")):
        res = tr.transcribe(b"dummy")
    assert res["status"] == "no_speech"
    assert res["segments"] == []
    assert res["audioSecs"] == 5.0


def test_get_media_bytes_prefers_direct_in_auto_mode():
    calls = []
    direct_sess = types.SimpleNamespace(proxies={})
    proxy_sess = types.SimpleNamespace(proxies={"https": "http://proxy"})
    ctx = types.SimpleNamespace(mode="auto", direct_session=direct_sess)

    def fake_get_bytes(sess, url, max_secs=60, max_bytes=60_000_000):
        calls.append(sess is direct_sess)
        return b"ok"

    with patch.object(app.fb, "get_bytes", side_effect=fake_get_bytes):
        assert app._get_media_bytes(ctx, proxy_sess, "https://video.fbcdn.net/x.m4a") == b"ok"
    assert calls == [True]


def test_get_media_bytes_falls_back_to_proxy_when_direct_fails():
    calls = []
    direct_sess = types.SimpleNamespace(proxies={})
    proxy_sess = types.SimpleNamespace(proxies={"https": "http://proxy"})
    ctx = types.SimpleNamespace(mode="auto", direct_session=direct_sess)

    def fake_get_bytes(sess, url, max_secs=60, max_bytes=60_000_000):
        calls.append(sess is direct_sess)
        if sess is direct_sess:
            raise RuntimeError("direct failed")
        return b"proxy_ok"

    with patch.object(app.fb, "get_bytes", side_effect=fake_get_bytes):
        assert app._get_media_bytes(ctx, proxy_sess, "https://video.fbcdn.net/x.m4a") == b"proxy_ok"
    assert calls == [True, False]


def test_get_media_bytes_respects_proxy_only_mode():
    calls = []
    direct_sess = types.SimpleNamespace(proxies={})
    proxy_sess = types.SimpleNamespace(proxies={"https": "http://proxy"})
    ctx = types.SimpleNamespace(mode="proxy", direct_session=direct_sess)

    def fake_get_bytes(sess, url, max_secs=60, max_bytes=60_000_000):
        calls.append(sess is direct_sess)
        return b"proxy_only"

    with patch.object(app.fb, "get_bytes", side_effect=fake_get_bytes):
        assert app._get_media_bytes(ctx, proxy_sess, "https://video.fbcdn.net/x.m4a") == b"proxy_only"
    assert calls == [False]
