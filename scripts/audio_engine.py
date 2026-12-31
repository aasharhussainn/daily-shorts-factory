"""Stage 5b — Voiceover (Free Edge-TTS w/ WordBoundary Timestamps + optional ElevenLabs),
Procedural Studio SFX, and Royalty-Free Ducked Documentary Background Music.
"""

from __future__ import annotations

import asyncio
import math
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np
import requests
from scipy.signal import butter, filtfilt

from scripts.core.config import env_str

SAMPLE_RATE = 44100
SCENE_PAUSE_SEC = 0.22


def _write_wav_stereo(path: Path, stereo: np.ndarray, sr: int = SAMPLE_RATE) -> None:
    clean = np.nan_to_num(stereo, nan=0.0, posinf=0.98, neginf=-0.98)
    clipped = np.clip(clean, -0.98, 0.98)
    pcm = (clipped * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _read_audio_as_stereo_float(path: Path, sr: int = SAMPLE_RATE) -> np.ndarray:
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(path),
        "-f",
        "f32le",
        "-acodec",
        "pcm_f32le",
        "-ac",
        "2",
        "-ar",
        str(sr),
        "pipe:1",
    ]
    res = subprocess.run(cmd, capture_output=True, check=True)
    arr = np.frombuffer(res.stdout, dtype=np.float32)
    return arr.reshape(-1, 2)


async def _edge_tts_scene(
    text: str, out_mp3: Path, voice: str, rate: str
) -> list[dict[str, Any]]:
    import edge_tts

    comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, boundary="WordBoundary")
    words: list[dict[str, Any]] = []
    with out_mp3.open("wb") as fh:
        async for chunk in comm.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                fh.write(chunk["data"])
            elif ctype == "WordBoundary":
                start_s = chunk["offset"] / 10_000_000.0
                dur_s = chunk["duration"] / 10_000_000.0
                words.append(
                    {
                        "word": chunk["text"],
                        "start": start_s,
                        "end": start_s + max(dur_s, 0.08),
                    }
                )
    return words


def _elevenlabs_scene(text: str, out_mp3: Path, api_key: str, voice_id: str) -> bool:
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    headers = {"xi-api-key": api_key, "Content-Type": "application/json"}
    payload = {
        "text": text,
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {"stability": 0.55, "similarity_boost": 0.78},
    }
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=40)
        if r.status_code == 200 and len(r.content) > 2000:
            out_mp3.write_bytes(r.content)
            return True
    except Exception as exc:
        print(f"[audio] ElevenLabs failed, falling back to free Edge-TTS: {exc}")
    return False


def _estimate_word_timings(text: str, total_dur: float) -> list[dict[str, Any]]:
    tokens = text.split()
    if not tokens:
        return []
    weights = [max(len(t), 2) + (3 if t[-1] in ".!?" else (1.5 if t[-1] in ",;:" else 0)) for t in tokens]
    wsum = sum(weights)
    t_cur = 0.04
    usable = max(total_dur - 0.08, 0.3)
    out = []
    for tok, w in zip(tokens, weights):
        dur = usable * (w / wsum)
        out.append({"word": tok, "start": t_cur, "end": t_cur + max(dur, 0.08)})
        t_cur += dur
    return out


def _synthesize_offline_mock_voice(text: str, out_wav: Path) -> tuple[float, list[dict[str, Any]]]:
    """Natural-cadence offline narration tone fallback when sandbox has no Edge-TTS network."""
    tokens = text.split()
    words_per_sec = 2.85
    duration = max(2.2, len(tokens) / words_per_sec + 0.35)
    n = int(duration * SAMPLE_RATE)
    t = np.linspace(0, duration, n, endpoint=False, dtype=np.float32)

    # Warm voiced-syllable cadence envelope so QA & playback sound smooth and synced
    words = _estimate_word_timings(text, duration)
    env = np.zeros(n, dtype=np.float32)
    f0 = np.full(n, 138.0, dtype=np.float32)
    for idx, w in enumerate(words):
        s_i = max(0, int(w["start"] * SAMPLE_RATE))
        e_i = min(n, int(w["end"] * SAMPLE_RATE))
        if e_i <= s_i:
            continue
        seg = np.linspace(0, math.pi, e_i - s_i, dtype=np.float32)
        env[s_i:e_i] = np.maximum(np.sin(seg), 0.0) ** 0.7
        pitch = 132.0 + 18.0 * math.sin(idx * 0.9)
        f0[s_i:e_i] = pitch

    phase = 2.0 * math.pi * np.cumsum(f0) / SAMPLE_RATE
    voice = (
        0.55 * np.sin(phase)
        + 0.25 * np.sin(2.0 * phase)
        + 0.12 * np.sin(3.0 * phase)
        + 0.05 * np.sin(4.0 * phase)
    )
    # Soft vocal formant band-pass (200Hz - 2200Hz)
    b, a = butter(3, [200 / (SAMPLE_RATE / 2), 2200 / (SAMPLE_RATE / 2)], btype="band")
    shaped = filtfilt(b, a, voice * env).astype(np.float32)
    peak = float(np.max(np.abs(shaped))) + 1e-6
    shaped = (shaped / peak) * 0.42
    stereo = np.stack([shaped, shaped], axis=1)
    _write_wav_stereo(out_wav, stereo)
    return duration, words


def _generate_sfx_wave(kind: str) -> np.ndarray:
    """Synthesize clean, royalty-free broadcast documentary SFX (stereo float32)."""
    rng = np.random.default_rng(42)
    if kind == "whoosh":
        dur = 0.34
        n = int(dur * SAMPLE_RATE)
        noise = rng.normal(0, 1, n).astype(np.float32)
        b, a = butter(3, [350 / (SAMPLE_RATE / 2), 3200 / (SAMPLE_RATE / 2)], btype="band")
        filt = filtfilt(b, a, noise).astype(np.float32)
        t = np.linspace(0, 1, n, dtype=np.float32)
        env = np.maximum(np.sin(math.pi * t), 0.0) ** 1.8
        # Subtle stereo sweep left -> right
        left = filt * env * (1.0 - 0.35 * t) * 0.28
        right = filt * env * (0.65 + 0.35 * t) * 0.28
        return np.stack([left, right], axis=1)

    if kind == "pop":
        dur = 0.14
        n = int(dur * SAMPLE_RATE)
        t = np.linspace(0, dur, n, dtype=np.float32)
        freq = 540.0 * np.exp(-t * 14.0) + 190.0
        phase = 2.0 * math.pi * np.cumsum(freq) / SAMPLE_RATE
        sig = np.sin(phase) * np.exp(-t * 28.0) * 0.32
        return np.stack([sig, sig], axis=1)

    if kind == "highlighter":
        dur = 0.42
        n = int(dur * SAMPLE_RATE)
        noise = rng.normal(0, 1, n).astype(np.float32)
        b, a = butter(3, [1400 / (SAMPLE_RATE / 2), 4800 / (SAMPLE_RATE / 2)], btype="band")
        filt = filtfilt(b, a, noise).astype(np.float32)
        t = np.linspace(0, 1, n, dtype=np.float32)
        env = np.maximum(np.sin(math.pi * t), 0.0) ** 1.1
        sig = filt * env * 0.16
        return np.stack([sig, sig], axis=1)

    if kind == "tick":
        dur = 0.85
        n = int(dur * SAMPLE_RATE)
        sig = np.zeros(n, dtype=np.float32)
        for i in range(6):
            idx = int(i * 0.12 * SAMPLE_RATE)
            t_len = int(0.03 * SAMPLE_RATE)
            if idx + t_len < n:
                tt = np.linspace(0, 0.03, t_len, dtype=np.float32)
                click = np.sin(2.0 * math.pi * (1200 + i * 90) * tt) * np.exp(-tt * 140.0)
                sig[idx : idx + t_len] += click * 0.24
        return np.stack([sig, sig], axis=1)

    if kind == "riser":
        dur = 0.65
        n = int(dur * SAMPLE_RATE)
        t = np.linspace(0, dur, n, dtype=np.float32)
        freq = 160.0 + (t / dur) ** 2 * 440.0
        phase = 2.0 * math.pi * np.cumsum(freq) / SAMPLE_RATE
        env = (t / dur) ** 1.5 * np.exp(-np.maximum(t - dur * 0.85, 0) * 18.0)
        sig = (np.sin(phase) * 0.6 + np.sin(phase * 1.5) * 0.25) * env * 0.20
        return np.stack([sig, sig], axis=1)

    return np.zeros((1, 2), dtype=np.float32)


def _generate_documentary_bgm(total_duration: float) -> np.ndarray:
    """Generate a subtle, warm, copyright-free curiosity documentary music bed."""
    n = int(total_duration * SAMPLE_RATE)
    t = np.linspace(0, total_duration, n, endpoint=False, dtype=np.float32)

    # Warm investigative documentary progression (Am9 -> Fmaj7 -> Cmaj9 -> Em7)
    chords = [
        [220.0, 261.63, 329.63, 493.88],  # Am9
        [174.61, 220.0, 261.63, 329.63],  # Fmaj7
        [130.81, 196.0, 246.94, 293.66],  # Cmaj9
        [164.81, 196.0, 246.94, 329.63],  # Em7
    ]
    bar_sec = 4.0
    left = np.zeros(n, dtype=np.float32)
    right = np.zeros(n, dtype=np.float32)

    num_bars = int(math.ceil(total_duration / bar_sec))
    for bar_i in range(num_bars):
        s_i = int(bar_i * bar_sec * SAMPLE_RATE)
        e_i = min(n, int((bar_i + 1) * bar_sec * SAMPLE_RATE))
        if e_i <= s_i:
            break
        tt = np.linspace(0, (e_i - s_i) / SAMPLE_RATE, e_i - s_i, endpoint=False, dtype=np.float32)
        env = np.minimum(tt / 0.35, 1.0) * np.minimum(((e_i - s_i) / SAMPLE_RATE - tt) / 0.45, 1.0)
        env = np.clip(env, 0.0, 1.0)
        chord = chords[bar_i % len(chords)]

        pad_l = np.zeros_like(tt)
        pad_r = np.zeros_like(tt)
        for ci, freq in enumerate(chord):
            detune = 1.0 + (0.0025 if ci % 2 == 0 else -0.0025)
            pad_l += np.sin(2.0 * math.pi * freq * tt) * 0.16
            pad_r += np.sin(2.0 * math.pi * (freq * detune) * tt) * 0.16

        # Subtle muted pulse every 0.5s (120 BPM documentary heartbeat)
        pulse_phase = (tt % 0.5)
        pulse = np.sin(2.0 * math.pi * (chord[0] * 0.5) * tt) * np.exp(-pulse_phase * 9.0) * 0.22

        left[s_i:e_i] += (pad_l + pulse) * env
        right[s_i:e_i] += (pad_r + pulse) * env

    # Low-pass filter so BGM sits warm and velvety under human speech
    b, a = butter(2, 1100.0 / (SAMPLE_RATE / 2), btype="low")
    left = filtfilt(b, a, left).astype(np.float32)
    right = filtfilt(b, a, right).astype(np.float32)

    # Gentle fade-in and fade-out
    fade_in = np.minimum(t / 0.6, 1.0)
    fade_out = np.minimum((total_duration - t) / 1.0, 1.0)
    fade = np.clip(fade_in * fade_out, 0.0, 1.0)
    return np.stack([left * fade, right * fade], axis=1)


def build_audio_track(
    plan: dict[str, Any], audio_dir: Path, mock: bool = False
) -> dict[str, Any]:
    """Generate per-scene voiceover + word timestamps + mixed SFX/ducked BGM master WAV."""
    audio_dir.mkdir(parents=True, exist_ok=True)
    voice_name = env_str("TTS_VOICE", "en-US-BrianNeural")
    voice_rate = env_str("TTS_RATE", "+6%")
    eleven_key = env_str("ELEVENLABS_API_KEY")
    eleven_voice = env_str("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM")

    scenes = plan.get("scenes", [])
    scene_timings: list[dict[str, Any]] = []
    all_words: list[dict[str, Any]] = []
    voice_segments: list[np.ndarray] = []

    cursor_sec = 0.40  # Exact 0.4s Topic Cover Frame intro (zero fade-from-black)
    voice_segments.append(np.zeros((int(cursor_sec * SAMPLE_RATE), 2), dtype=np.float32))

    tts_engine_used = "edge-tts"
    edge_tts_available = True

    for sc in scenes:
        sid = int(sc.get("scene_id", len(scene_timings) + 1))
        text = str(sc.get("narration", "")).strip()
        mp3_path = audio_dir / f"scene_{sid:02d}.mp3"
        wav_fallback = audio_dir / f"scene_{sid:02d}.wav"

        words: list[dict[str, Any]] = []
        audio_arr: np.ndarray | None = None

        # 1. Optional ElevenLabs override
        if eleven_key and not mock:
            if _elevenlabs_scene(text, mp3_path, eleven_key, eleven_voice):
                audio_arr = _read_audio_as_stereo_float(mp3_path)
                dur = len(audio_arr) / SAMPLE_RATE
                words = _estimate_word_timings(text, dur)
                tts_engine_used = "elevenlabs"

        # 2. Free Edge-TTS neural voiceover (retries alternate voices if needed)
        if audio_arr is None and edge_tts_available:
            voices_to_try = [voice_name, "en-US-BrianNeural", "en-US-GuyNeural"]
            seen_v: set[str] = set()
            for v_cand in voices_to_try:
                if v_cand in seen_v:
                    continue
                seen_v.add(v_cand)
                try:
                    words = asyncio.run(
                        asyncio.wait_for(_edge_tts_scene(text, mp3_path, v_cand, voice_rate), timeout=15)
                    )
                    if mp3_path.exists() and mp3_path.stat().st_size > 1000:
                        audio_arr = _read_audio_as_stereo_float(mp3_path)
                        if not words:
                            words = _estimate_word_timings(text, len(audio_arr) / SAMPLE_RATE)
                        tts_engine_used = f"edge-tts ({v_cand})"
                        break
                except Exception as exc:
                    print(f"[audio] Edge-TTS ({v_cand}) unavailable ({exc})")
            if audio_arr is None:
                edge_tts_available = False

        # 3. Free gTTS real-speech fallback (no API key required)
        if audio_arr is None:
            try:
                from gtts import gTTS

                gtts_mp3 = audio_dir / f"scene_{sid:02d}_gtts.mp3"
                gTTS(text=text, lang="en", tld="com").save(str(gtts_mp3))
                if gtts_mp3.exists() and gtts_mp3.stat().st_size > 1000:
                    # Slight +8% natural Shorts speed-up via FFmpeg atempo
                    fast_wav = audio_dir / f"scene_{sid:02d}_gtts_fast.wav"
                    subprocess.run(
                        [
                            "ffmpeg",
                            "-y",
                            "-hide_banner",
                            "-loglevel",
                            "error",
                            "-i",
                            str(gtts_mp3),
                            "-filter:a",
                            "atempo=1.08",
                            str(fast_wav),
                        ],
                        check=True,
                    )
                    audio_arr = _read_audio_as_stereo_float(fast_wav)
                    words = _estimate_word_timings(text, len(audio_arr) / SAMPLE_RATE)
                    tts_engine_used = "gtts-free"
            except Exception as exc:
                print(f"[audio] gTTS unavailable ({exc}); using offline synth fallback.")

        # 4. Deterministic offline fallback
        if audio_arr is None:
            dur, words = _synthesize_offline_mock_voice(text, wav_fallback)
            audio_arr = _read_audio_as_stereo_float(wav_fallback)
            tts_engine_used = "offline_synth_fallback"

        # Normalize voice loudness consistently
        peak = float(np.max(np.abs(audio_arr))) + 1e-6
        audio_arr = (audio_arr / peak) * 0.85

        scene_dur = len(audio_arr) / SAMPLE_RATE
        scene_start = cursor_sec
        scene_end = scene_start + scene_dur + SCENE_PAUSE_SEC

        for w in words:
            all_words.append(
                {
                    "word": w["word"],
                    "start": round(scene_start + w["start"], 3),
                    "end": round(scene_start + w["end"], 3),
                    "scene_id": sid,
                }
            )

        scene_timings.append(
            {
                "scene_id": sid,
                "start": round(scene_start, 3),
                "end": round(scene_end, 3),
                "duration": round(scene_end - scene_start, 3),
                "sfx": sc.get("sfx", "whoosh"),
            }
        )

        voice_segments.append(audio_arr)
        voice_segments.append(np.zeros((int(SCENE_PAUSE_SEC * SAMPLE_RATE), 2), dtype=np.float32))
        cursor_sec = scene_end

    # Tight crisp tail (0.12s) so YouTube Shorts loop seamlessly back to frame 0 before viewers swipe!
    tail_sec = 0.12
    voice_segments.append(np.zeros((int(tail_sec * SAMPLE_RATE), 2), dtype=np.float32))
    total_duration = cursor_sec + tail_sec

    voice_track = np.concatenate(voice_segments, axis=0)
    total_samples = len(voice_track)
    total_duration = total_samples / SAMPLE_RATE

    # Generate documentary BGM and duck smoothly wherever voice is active
    bgm = _generate_documentary_bgm(total_duration)
    if len(bgm) > total_samples:
        bgm = bgm[:total_samples]
    elif len(bgm) < total_samples:
        pad = np.zeros((total_samples - len(bgm), 2), dtype=np.float32)
        bgm = np.concatenate([bgm, pad], axis=0)

    # Smooth RMS speech activity envelope for musical ducking
    voice_mono = np.abs(voice_track[:, 0]) + np.abs(voice_track[:, 1])
    win = int(0.18 * SAMPLE_RATE)
    kernel = np.ones(win, dtype=np.float32) / win
    activity = np.convolve(voice_mono, kernel, mode="same")
    duck_gain = np.where(activity > 0.03, 0.13, 0.28).astype(np.float32)
    # Smooth ducking transitions
    duck_gain = np.convolve(duck_gain, kernel, mode="same")
    bgm_ducked = bgm * duck_gain[:, None]

    # Overlay studio SFX: subtle hook riser + scene transition whooshes + soft pops on stat/callout cards
    sfx_track = np.zeros((total_samples, 2), dtype=np.float32)

    def _place_sfx(kind: str, at_sec: float, gain: float = 1.0) -> None:
        if not kind or kind == "none":
            return
        wave_arr = _generate_sfx_wave(kind) * float(gain)
        idx = max(0, int(at_sec * SAMPLE_RATE))
        end_idx = min(total_samples, idx + len(wave_arr))
        if end_idx > idx:
            sfx_track[idx:end_idx] += wave_arr[: end_idx - idx]

    # Subtle modern riser right on the opening hook (0.05s)
    if scene_timings:
        _place_sfx("riser", 0.05, gain=0.75)

    pop_templates = {
        "stat_counter",
        "stat_bars",
        "stat_callout",
        "comparison_split",
        "comparison_card",
        "fact_callout",
        "svg_callout",
        "quote_card",
    }

    for sc, st in zip(scenes, scene_timings):
        kind = str(st.get("sfx") or "whoosh").lower()
        t_start = float(st["start"])
        if kind != "none":
            # Softened transition whoosh cleanly under narration
            _place_sfx(kind, t_start - 0.06, gain=0.55 if kind == "whoosh" else 0.72)

        tpl = str(sc.get("template") or sc.get("overlay_type") or "").lower()
        if tpl in pop_templates and kind != "pop":
            _place_sfx("pop", t_start + 0.18, gain=0.65)

    master = voice_track + bgm_ducked + sfx_track
    # Soft limiter to keep punchy loudness without clipping
    master = np.tanh(master * 1.05) * 0.94

    master_wav = audio_dir / "master_audio.wav"
    _write_wav_stereo(master_wav, master)
    print(
        f"[audio] Master audio ready ({total_duration:.2f}s, {len(all_words)} synced words, "
        f"engine={tts_engine_used}) -> {master_wav}"
    )

    return {
        "master_wav": str(master_wav),
        "total_duration": round(total_duration, 3),
        "tts_engine": tts_engine_used,
        "scene_timings": scene_timings,
        "words": all_words,
    }


def mix_cut_sfx_into_master(
    master_wav: Path,
    cut_timestamps: list[float],
    gain: float = 0.42,
) -> None:
    """Overlay subtle whoosh SFX at mid-scene 2-4s B-roll cut boundaries."""
    if not master_wav.exists() or not cut_timestamps:
        return
    arr = _read_audio_as_stereo_float(master_wav, sr=SAMPLE_RATE).copy()
    total_samples = len(arr)
    whoosh = _generate_sfx_wave("whoosh") * float(gain)

    for ts in sorted(set(round(float(t), 2) for t in cut_timestamps)):
        if ts < 0.6:
            continue
        idx = int((ts - 0.05) * SAMPLE_RATE)
        if idx < 0 or idx >= total_samples:
            continue
        end_idx = min(total_samples, idx + len(whoosh))
        arr[idx:end_idx] += whoosh[: end_idx - idx]

    arr = np.tanh(arr * 1.02) * 0.96
    _write_wav_stereo(master_wav, arr, sr=SAMPLE_RATE)
    print(f"[audio] Mixed {len(cut_timestamps)} subtle cut-transition whoosh(es) into {master_wav.name}")

