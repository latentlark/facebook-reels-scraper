"""Local Whisper (faster-whisper, CPU int8) + no-speech / low-confidence filter. Imported lazily."""
from __future__ import annotations
import io, math, os, threading, time
os.environ.setdefault("OMP_WAIT_POLICY", "PASSIVE")  # avoid spin-waiting under cgroup CPU quota


def eff_cpus():
    """Real CPU allowance. os.cpu_count() reports the host (e.g. 16) while Apify gives 1 vCPU per 4 GB;
    oversubscribing OpenMP threads under a CPU quota stalls Whisper almost completely."""
    try:
        q, per = open("/sys/fs/cgroup/cpu.max").read().split()[:2]
        if q != "max":
            return max(1, math.ceil(int(q) / int(per)))
    except Exception:
        pass
    mb = os.environ.get("APIFY_MEMORY_MBYTES") or os.environ.get("ACTOR_MEMORY_MBYTES")
    if mb:
        return max(1, math.ceil(int(mb) / 4096))
    return max(1, os.cpu_count() or 1)


_models = {}; _lock = threading.Lock()
HALLU = {"thank you.", "thank you", "thanks for watching!", "thanks for watching.", "thanks for watching", "you", "bye.", "bye",
         "subscribe", "please subscribe.", "♪", "music", "[music]", "(music)", "danke.", "vielen dank.", "gracias.", "merci."}


def decode(data: bytes):
    import av, numpy as np
    out = []
    with av.open(io.BytesIO(data)) as c:
        st = next((s for s in c.streams if s.type == "audio"), None)
        if st is None:
            return None
        rs = av.AudioResampler(format="flt", layout="mono", rate=16000)
        for fr in c.decode(st):
            for f in rs.resample(fr):
                out.append(f.to_ndarray().reshape(-1))
        for f in rs.resample(None):
            out.append(f.to_ndarray().reshape(-1))
    return np.concatenate(out).astype("float32") if out else None


def _vad_speech_secs(audio) -> float:
    from faster_whisper.vad import get_speech_timestamps, VadOptions
    chunks = get_speech_timestamps(audio, VadOptions())
    return sum((c["end"] - c["start"]) for c in chunks) / 16000.0


def _model(size):
    if size not in _models:
        from faster_whisper import WhisperModel
        _models[size] = WhisperModel(size, device="cpu", compute_type="int8", cpu_threads=eff_cpus())
    return _models[size]


def judge(segs, info, speech_s):
    words = sum(len(s["text"].split()) for s in segs)
    text = " ".join(s["text"] for s in segs).strip()
    if speech_s < 1.5 or words < 3 or text.lower() in HALLU:
        return "no_speech"
    if any(s.get("_cr", 0) > 2.4 for s in segs):
        return "low_confidence"
    if info.language_probability < 0.5 and words < 12:
        return "low_confidence"
    lp = [s["_lp"] for s in segs if s.get("_lp") is not None]
    if lp and sum(lp) / len(lp) < -1.0:
        return "low_confidence"
    return "ok"


def transcribe(data: bytes, size="base", language=None, beam=1, deadline=None):
    """-> dict(status, segments, language, languageProbability, audioSecs, speechSecs, cpuSecs, wallSecs)"""
    if deadline and time.time() > deadline:
        return {"status": "skipped_time_limit", "segments": []}
    # Decode outside _lock so audio decoding overlaps with Whisper on the previous reel.
    t0 = time.process_time(); w0 = time.time()
    audio = decode(data)
    if audio is None or len(audio) < 16000 * 0.5:
        return {"status": "no_audio", "segments": [], "cpuSecs": round(time.process_time() - t0, 2),
                "wallSecs": round(time.time() - w0, 2)}
    audio_secs = round(len(audio) / 16000, 1)
    with _lock:
        if deadline and time.time() > deadline:  # waited for the Whisper lock past the run time budget
            return {"status": "skipped_time_limit", "segments": []}
        t_in = time.process_time(); w_in = time.time()
        # Fast pre-VAD gate: skip Whisper on silent/music-only reels (< 1.5s speech) without invoking the model.
        if _vad_speech_secs(audio) < 1.5:
            return {"status": "no_speech", "segments": [], "language": None, "languageProbability": None,
                    "audioSecs": audio_secs, "speechSecs": 0.0,
                    "cpuSecs": round(time.process_time() - t_in, 2), "wallSecs": round(time.time() - w_in, 2)}
        m = _model(size)
        # Cap fallback retries to (0.0, 0.4) with best_of=2 (avoids faster-whisper's default 6-temp x best_of=5
        # CPU explosion on noisy/music reels that judge() later discards as unbilled low_confidence).
        segs, info = m.transcribe(audio, vad_filter=True, beam_size=beam, best_of=2, temperature=(0.0, 0.4),
                                  language=language or None, condition_on_previous_text=False)
        out = [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(), "_cr": s.compression_ratio,
                "_lp": s.avg_logprob} for s in segs if s.text.strip()]
        speech = sum(s["end"] - s["start"] for s in out)
        status = judge(out, info, speech)
        for s in out:
            s.pop("_cr", None); s.pop("_lp", None)
        return {"status": status, "segments": out, "language": info.language,
                "languageProbability": round(info.language_probability, 3), "audioSecs": audio_secs,
                "speechSecs": round(speech, 1), "cpuSecs": round(time.process_time() - t_in, 2),
                "wallSecs": round(time.time() - w_in, 2)}
