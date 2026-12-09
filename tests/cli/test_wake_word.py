"""Tests for the "Hi Lisa" wake phrase."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from openjarvis.cli import _wake_word
from openjarvis.cli._voice_chat import VOICE_EXIT
from openjarvis.speech import voice_io

_SPEECH = voice_io._frames_to_wav([b"\x00\x40" * 1024], 16000)
_SILENCE = voice_io._frames_to_wav([b"\x00\x00" * 1024], 16000)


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


def _record(monkeypatch: pytest.MonkeyPatch, *clips: bytes) -> None:
    monkeypatch.setattr(
        voice_io, "record_until_silence", MagicMock(side_effect=list(clips))
    )


def test_waits_past_silence_and_chatter(monkeypatch: pytest.MonkeyPatch) -> None:
    _record(monkeypatch, _SILENCE, _SPEECH, _SPEECH)
    session = _session("some other talk", "Hi Lisa, what is two plus two?")

    result = _wake_word.listen_for_wake(MagicMock(), session)

    assert result == "what is two plus two?"
    assert session.get_stt_backend().transcribe.call_count == 2


def test_bare_wake_phrase_records_the_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _record(monkeypatch, _SPEECH)
    follow_up = MagicMock(return_value="open the pod bay doors")
    monkeypatch.setattr(_wake_word, "record_voice", follow_up)

    result = _wake_word.listen_for_wake(MagicMock(), _session("Hi Lisa."))

    assert result == "open the pod bay doors"


def test_stop_phrase_ends_the_chat(monkeypatch: pytest.MonkeyPatch) -> None:
    _record(monkeypatch, _SPEECH)

    result = _wake_word.listen_for_wake(
        MagicMock(), _session("Hi Lisa, stop listening.")
    )

    assert result is VOICE_EXIT


def test_cloud_transcription_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    recorder = MagicMock()
    monkeypatch.setattr(voice_io, "record_until_silence", recorder)

    result = _wake_word.listen_for_wake(MagicMock(), _session(backend_id="openai"))

    assert result is VOICE_EXIT
    recorder.assert_not_called()
