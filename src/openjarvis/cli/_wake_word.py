"""Hands-free "Hi Lisa" wake phrase for the interactive voice chat.

Each utterance the microphone picks up is transcribed on this machine and
thrown away unless it starts with the wake phrase.
"""

from __future__ import annotations

import io
import re
import wave
from typing import Any, Optional

from openjarvis.cli._voice_chat import (
    VOICE_EXIT,
    VoiceSession,
    _terminal_safe_text,
)

# Whisper spells a short greeting and name several ways.
_WAKE_PHRASE = re.compile(
    r"^\W*(?:hi|hey|hello|high|hay)\b\W*(?:lisa|liza|leesa|lisah)\b[\s,.!?:;-]*",
    re.IGNORECASE,
)
_MIN_THRESHOLD = 40  # quietest speech level worth transcribing
_TARGET_PEAK = 20000  # quiet recordings are raised toward this peak
_MAX_GAIN = 100.0
# Returned for "Hi Lisa, stop listening"; VOICE_EXIT means something failed.
STOP_LISTENING = object()
_STOP_PHRASES = frozenset({"goodbye", "bye", "stop listening"})
# Audio is only ever sent to a backend that runs locally: an always-open
# microphone must not stream the room to a cloud transcription service.
_LOCAL_STT_BACKENDS = frozenset({"faster-whisper"})


def match_wake_phrase(text: str) -> Optional[str]:
    """Return what follows the wake phrase, or None if *text* lacks it."""
    match = _WAKE_PHRASE.match(text)
    return None if match is None else text[match.end() :].strip()


def _ambient_threshold() -> int:
    """Pick a speech level from a short reading of this microphone's background.

    A fixed level suits a loud, well-tuned microphone; many laptop microphones
    deliver speech far quieter than that, so it is set just above the noise.
    """
    import numpy as np
    import sounddevice as sd

    from openjarvis.speech.voice_io import _SAMPLE_RATE, _SILENCE_THRESHOLD

    clip = sd.rec(
        int(0.7 * _SAMPLE_RATE), samplerate=_SAMPLE_RATE, channels=1, dtype="int16"
    )
    sd.wait()
    noise = float(np.sqrt(np.mean(clip.astype("float64") ** 2)))
    return int(min(max(noise * 8, _MIN_THRESHOLD), _SILENCE_THRESHOLD))


def _has_sound(wav_bytes: bytes, threshold: int) -> bool:
    """Whether any part of the recording is louder than *threshold*."""
    from openjarvis.speech.voice_io import _CHUNK, _rms

    with wave.open(io.BytesIO(wav_bytes)) as wav:
        while frames := wav.readframes(_CHUNK):
            if _rms(frames) > threshold:
                return True
    return False


def _chime() -> None:
    """Play a short tone so you know Lisa heard her name (no window needed)."""
    try:
        import numpy as np
        import sounddevice as sd

        t = np.linspace(0, 0.15, int(0.15 * 24000), endpoint=False)
        tone = 0.2 * np.sin(2 * np.pi * 880 * t) * np.hanning(t.size)
        sd.play(tone.astype("float32"), 24000)
        sd.wait()
    except Exception:
        pass  # a missing sound device must not stop listening


def _louder(wav_bytes: bytes) -> bytes:
    """Raise a quiet recording so speech recognition gets a usable signal."""
    import numpy as np

    with wave.open(io.BytesIO(wav_bytes)) as wav:
        params, frames = wav.getparams(), wav.readframes(wav.getnframes())
    samples = np.frombuffer(frames, dtype="<i2").astype("float64")
    peak = float(np.abs(samples).max()) if samples.size else 0.0
    if peak == 0 or peak >= _TARGET_PEAK:
        return wav_bytes
    samples = np.clip(samples * min(_TARGET_PEAK / peak, _MAX_GAIN), -32768, 32767)
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams(params)
        wav.writeframes(samples.astype("<i2").tobytes())
    return out.getvalue()


def _hear(backend: Any, threshold: int, **kwargs: Any) -> Optional[str]:
    """Record one utterance and return its text, or None if it was silent."""
    from openjarvis.speech.voice_io import record_until_silence

    audio = record_until_silence(silence_threshold=threshold)
    if not _has_sound(audio, threshold):
        return None
    return backend.transcribe(_louder(audio), **kwargs).text.strip()


def listen_for_wake(
    console: Any, session: VoiceSession, *, show_heard: bool = True
) -> Optional[str] | object:
    """Block until "Hi Lisa" is heard, then return the request that goes with it."""
    backend = session.get_stt_backend()
    if getattr(backend, "backend_id", "") not in _LOCAL_STT_BACKENDS:
        console.print(
            "[red]The wake word needs local speech-to-text (faster-whisper). "
            "Install it with: uv sync --extra desktop[/red]"
        )
        return VOICE_EXIT

    language = session.get_stt_language()
    wake_kwargs: dict[str, Any] = {"format": "wav", "language": language or "en"}
    if getattr(backend, "supports_hotwords", False):
        wake_kwargs["hotwords"] = "Lisa"

    try:
        threshold = _ambient_threshold()
        console.print('[dim cyan]Say "Hi Lisa"… (Ctrl+C to quit)[/dim cyan]')
        while True:
            heard = _hear(backend, threshold, **wake_kwargs)
            if not heard:
                continue
            request = match_wake_phrase(heard)
            if request is not None:
                break
            # Shown on screen only (never when running in the background, where
            # the output goes to a log file) so a missed wake phrase is easy to spot.
            if show_heard:
                console.print(f"[dim]heard: {_terminal_safe_text(heard)}[/dim]")

        _chime()
        if not request:
            console.print("[magenta]Lisa:[/magenta] Yes?")
            request = _hear(backend, threshold, format="wav", language=language)
            if not request:
                console.print("[dim]Nothing heard — try again.[/dim]")
                return None
    except KeyboardInterrupt:
        return VOICE_EXIT
    except Exception as exc:
        console.print(f"[red]Voice error: {_terminal_safe_text(exc)}[/red]")
        return VOICE_EXIT

    if request.lower().strip(" .!?") in _STOP_PHRASES:
        return STOP_LISTENING
    console.print(f"[bold]You (voice):[/bold] {_terminal_safe_text(request)}")
    return request


__all__ = ["STOP_LISTENING", "listen_for_wake", "match_wake_phrase"]
