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
    record_voice,
)

# Whisper spells a short greeting and name several ways.
_WAKE_PHRASE = re.compile(
    r"^\W*(?:hi|hey|hello|high|hay)\b\W*(?:lisa|liza|leesa|lisah)\b[\s,.!?:;-]*",
    re.IGNORECASE,
)
_STOP_PHRASES = frozenset({"goodbye", "bye", "stop listening"})
# Audio is only ever sent to a backend that runs locally: an always-open
# microphone must not stream the room to a cloud transcription service.
_LOCAL_STT_BACKENDS = frozenset({"faster-whisper"})


def match_wake_phrase(text: str) -> Optional[str]:
    """Return what follows the wake phrase, or None if *text* lacks it."""
    match = _WAKE_PHRASE.match(text)
    return None if match is None else text[match.end() :].strip()


def _has_sound(wav_bytes: bytes) -> bool:
    """Whether any part of the recording is louder than the silence threshold."""
    from openjarvis.speech.voice_io import _CHUNK, _SILENCE_THRESHOLD, _rms

    with wave.open(io.BytesIO(wav_bytes)) as wav:
        while frames := wav.readframes(_CHUNK):
            if _rms(frames) > _SILENCE_THRESHOLD:
                return True
    return False


def listen_for_wake(console: Any, session: VoiceSession) -> Optional[str] | object:
    """Block until "Hi Lisa" is heard, then return the request that goes with it."""
    from openjarvis.speech.voice_io import record_until_silence

    backend = session.get_stt_backend()
    if getattr(backend, "backend_id", "") not in _LOCAL_STT_BACKENDS:
        console.print(
            "[red]The wake word needs local speech-to-text (faster-whisper). "
            "Install it with: uv sync --extra desktop[/red]"
        )
        return VOICE_EXIT

    kwargs: dict[str, Any] = {
        "format": "wav",
        "language": session.get_stt_language() or "en",
    }
    if getattr(backend, "supports_hotwords", False):
        kwargs["hotwords"] = "Lisa"

    console.print('[dim cyan]Say "Hi Lisa"… (Ctrl+C to quit)[/dim cyan]')
    try:
        while True:
            audio = record_until_silence()
            if not _has_sound(audio):
                continue
            request = match_wake_phrase(backend.transcribe(audio, **kwargs).text)
            if request is not None:
                break
    except KeyboardInterrupt:
        return VOICE_EXIT
    except Exception as exc:
        console.print(f"[red]Voice error: {_terminal_safe_text(exc)}[/red]")
        return VOICE_EXIT

    if not request:
        console.bell()
        console.print("[magenta]Lisa:[/magenta] Yes?")
        return record_voice(console, session)
    if request.lower().strip(" .!?") in _STOP_PHRASES:
        return VOICE_EXIT
    console.print(f"[bold]You (voice):[/bold] {_terminal_safe_text(request)}")
    return request


__all__ = ["listen_for_wake", "match_wake_phrase"]
