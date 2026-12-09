"""Tests for the "Hi Lisa" wake phrase."""

from __future__ import annotations

import io
import wave
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from openjarvis.cli import _wake_word
from openjarvis.cli._voice_chat import VOICE_EXIT
from openjarvis.cli._wake_word import STOP_LISTENING
from openjarvis.speech import voice_io


def _clip(level: int) -> bytes:
    """One chunk of constant-amplitude 16 kHz audio (the level is its RMS)."""
    return voice_io._frames_to_wav(
        [level.to_bytes(2, "little", signed=True) * 1024], 16000
    )


_SPEECH = _clip(16000)
_QUIET_SPEECH = _clip(120)
_SILENCE = _clip(0)


@pytest.fixture(autouse=True)
def fixed_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_wake_word, "_ambient_threshold", lambda: 40)
    monkeypatch.setattr(_wake_word, "_chime", lambda: None)


@pytest.mark.parametrize(
    ("heard", "request_text"),
    [
        ("Hi Lisa", ""),
        (" Hey, Liza.", ""),
        ("Hi Lisa, what time is it?", "what time is it?"),
        ("hello lisa tell me a joke", "tell me a joke"),
    ],
)
def test_wake_phrase_matches(heard: str, request_text: str) -> None:
    assert _wake_word.match_wake_phrase(heard) == request_text


@pytest.mark.parametrize(
    "heard",
    ["Lisa", "Hi there", "I said hi Lisa yesterday", "Hi Lisbon", "Highlight this"],
)
def test_other_speech_is_ignored(heard: str) -> None:
    assert _wake_word.match_wake_phrase(heard) is None


def _session(*heard: str, backend_id: str = "faster-whisper") -> MagicMock:
    backend = MagicMock(backend_id=backend_id, supports_hotwords=True)
    backend.transcribe.side_effect = [SimpleNamespace(text=t) for t in heard]
    session = MagicMock()
    session.get_stt_backend.return_value = backend
    session.get_stt_language.return_value = None
    return session


def _record(monkeypatch: pytest.MonkeyPatch, *clips: bytes) -> MagicMock:
    recorder = MagicMock(side_effect=list(clips))
    monkeypatch.setattr(voice_io, "record_until_silence", recorder)
    return recorder


def test_waits_past_silence_and_chatter(monkeypatch: pytest.MonkeyPatch) -> None:
    _record(monkeypatch, _SILENCE, _SPEECH, _SPEECH)
    session = _session("some other talk", "Hi Lisa, what is two plus two?")
    console = MagicMock()

    result = _wake_word.listen_for_wake(console, session)

    assert result == "what is two plus two?"
    assert session.get_stt_backend().transcribe.call_count == 2
    shown = [str(call.args[0]) for call in console.print.call_args_list]
    assert any("heard: some other talk" in line for line in shown)


def test_bare_wake_phrase_listens_for_the_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _record(monkeypatch, _SPEECH, _SPEECH)

    result = _wake_word.listen_for_wake(
        MagicMock(), _session("Hi Lisa.", "open the pod bay doors")
    )

    assert result == "open the pod bay doors"


def test_silence_after_the_wake_phrase_gives_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _record(monkeypatch, _SPEECH, _SILENCE)

    assert _wake_word.listen_for_wake(MagicMock(), _session("Hi Lisa")) is None


def test_quiet_microphone_is_still_heard(monkeypatch: pytest.MonkeyPatch) -> None:
    recorder = _record(monkeypatch, _QUIET_SPEECH)
    session = _session("Hi Lisa, are you there?")

    result = _wake_word.listen_for_wake(MagicMock(), session)

    assert result == "are you there?"
    assert recorder.call_args.kwargs["silence_threshold"] == 40
    sent = session.get_stt_backend().transcribe.call_args.args[0]
    with wave.open(io.BytesIO(sent)) as wav:
        peak = max(abs(s) for s in memoryview(wav.readframes(8)).cast("h"))
    assert peak > 10000  # raised before recognition


def test_stop_phrase_ends_the_chat(monkeypatch: pytest.MonkeyPatch) -> None:
    _record(monkeypatch, _SPEECH)

    result = _wake_word.listen_for_wake(
        MagicMock(), _session("Hi Lisa, stop listening.")
    )

    assert result is STOP_LISTENING


def test_cloud_transcription_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    recorder = _record(monkeypatch)

    result = _wake_word.listen_for_wake(MagicMock(), _session(backend_id="openai"))

    assert result is VOICE_EXIT
    recorder.assert_not_called()
