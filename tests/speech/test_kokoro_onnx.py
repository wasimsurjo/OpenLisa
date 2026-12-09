"""Tests for the ONNX Kokoro backend's model-file lookup."""

from __future__ import annotations

from pathlib import Path

import pytest

from openjarvis.speech import kokoro_onnx_tts


def _add_assets(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name in kokoro_onnx_tts._ASSETS:
        (folder / name).write_bytes(b"x")
    return folder


def test_finds_model_under_hf_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("KOKORO_MODEL_DIR", raising=False)
    monkeypatch.setenv("HF_HOME", str(tmp_path))
    folder = _add_assets(tmp_path / "kokoro-onnx")

    assert kokoro_onnx_tts._model_dir() == folder


def test_missing_files_are_unhealthy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("KOKORO_MODEL_DIR", str(tmp_path))
    backend = kokoro_onnx_tts.KokoroOnnxTTSBackend()

    assert backend.health() is False
    with pytest.raises(RuntimeError, match="KOKORO_MODEL_DIR"):
        backend.synthesize("hello")
